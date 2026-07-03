"""Neo4j 저장 — 뼈대 upsert + throwaway 가드 (승계·정제).

승계: robo-data-analyzer shared/neo4j/{neo4j_client,schema_constraints,nodes,edges}.
헌법 X(파괴 안전): `NEO4J_DATABASE`가 허용목록(기본 {"skill"}) 밖이면 **연결·write·wipe 전부
거부**한다(실데이터 neo4j DB 완전 보호). 헌법 VIII: 노드 라벨=antlr type 단일, id 단일키,
빈값 미저장(SET n += nonempty). (contracts/neo4j-schema-contract.md)
"""
from __future__ import annotations

import os
import re
from typing import Iterable

from neo4j import GraphDatabase

from skillkit.props import nonempty

# ── throwaway 가드 ────────────────────────────────────────────
_DEFAULT_ALLOWLIST = {"skill"}


def _db_allowlist() -> set[str]:
    """허용 DB 목록 — 기본 {"skill"}. env SKILLKIT_DB_ALLOWLIST(콤마)로만 확장."""
    raw = os.environ.get("SKILLKIT_DB_ALLOWLIST", "")
    extra = {d.strip() for d in raw.split(",") if d.strip()}
    return _DEFAULT_ALLOWLIST | extra


class ThrowawayGuardError(RuntimeError):
    """허용목록 밖 DB 접근 시도 — 실데이터 보호 차단."""


# 동적 라벨/관계명 안전화 — antlr type(UPPER_SNAKE)만 허용, 그 외 문자 차단.
_SAFE_IDENT = re.compile(r"[^A-Za-z0-9_]")


def _safe_label(name: str) -> str:
    s = _SAFE_IDENT.sub("", name or "")
    if not s:
        raise ValueError(f"invalid label/rel: {name!r}")
    return s


class GraphStore:
    """throwaway DB 전용 그래프 저장소. 허용목록 밖이면 연결 자체를 거부."""

    def __init__(self, uri: str, user: str, password: str, database: str):
        allow = _db_allowlist()
        if database not in allow:
            raise ThrowawayGuardError(
                f"거부: NEO4J_DATABASE={database!r} 는 허용목록 {sorted(allow)} 밖 - "
                "연결/write/wipe 전부 차단(실데이터 보호). throwaway DB(예: skill)만 허용."
            )
        self._db = database
        self._driver = GraphDatabase.driver(uri, auth=(user, password))

    def _session(self):
        return self._driver.session(database=self._db)

    # ── 스키마 (idempotent) ──────────────────────────────────
    _CONSTRAINTS = [
        "CREATE CONSTRAINT uniq_schema   IF NOT EXISTS FOR (s:SCHEMA)   REQUIRE s.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_table    IF NOT EXISTS FOR (t:TABLE)    REQUIRE t.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_column   IF NOT EXISTS FOR (c:COLUMN)   REQUIRE c.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_package  IF NOT EXISTS FOR (p:PACKAGE)  REQUIRE p.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_rule     IF NOT EXISTS FOR (r:RULE)     REQUIRE r.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_example  IF NOT EXISTS FOR (e:EXAMPLE)  REQUIRE e.id IS UNIQUE",
        "CREATE CONSTRAINT uniq_question IF NOT EXISTS FOR (q:QUESTION) REQUIRE q.id IS UNIQUE",
    ]
    _INDEXES = [
        "CREATE INDEX table_schema IF NOT EXISTS FOR (t:TABLE) ON (t.schema)",
    ]

    def ensure_schema(self) -> None:
        with self._session() as s:
            for q in self._CONSTRAINTS + self._INDEXES:
                s.run(q).consume()

    def wipe(self) -> None:
        """throwaway DB 전량 삭제 — 가드가 이미 __init__에서 DB를 검증."""
        with self._session() as s:
            s.run("MATCH (n) DETACH DELETE n").consume()

    # ── upsert ───────────────────────────────────────────────
    def merge_nodes(self, nodes: Iterable[dict]) -> int:
        """[{label, id, props}] → 라벨별 UNWIND MERGE {id} SET n += nonempty(props)."""
        by_label: dict[str, list[dict]] = {}
        for n in nodes:
            item = {"id": n["id"], "props": nonempty(n.get("props") or {})}
            by_label.setdefault(_safe_label(n["label"]), []).append(item)
        total = 0
        with self._session() as s:
            for label, items in by_label.items():
                q = (f"UNWIND $items AS item MERGE (x:`{label}` {{id: item.id}}) "
                     f"SET x += item.props RETURN count(x) AS c")
                total += s.run(q, items=items).single()["c"]
        return total

    def merge_edges(self, edges: Iterable[dict]) -> int:
        """[{rel_type, from_id, to_id, props?}] → 관계별 MATCH(id)-MERGE. 무라벨 MATCH(끝점 라벨 다양)."""
        by_rel: dict[str, list[dict]] = {}
        for e in edges:
            item = {"from_id": e["from_id"], "to_id": e["to_id"], "props": e.get("props") or {}}
            by_rel.setdefault(_safe_label(e["rel_type"]), []).append(item)
        total = 0
        with self._session() as s:
            for rel, items in by_rel.items():
                q = (f"UNWIND $items AS item "
                     f"MATCH (a {{id: item.from_id}}) MATCH (b {{id: item.to_id}}) "
                     f"MERGE (a)-[r:`{rel}`]->(b) SET r += item.props RETURN count(r) AS c")
                total += s.run(q, items=items).single()["c"]
        return total

    def fetch_nodes_by_label(self, label: str) -> list[dict]:
        """라벨별 노드 조회 (link이 TABLE 조회에 사용) → [{id, props}]."""
        with self._session() as s:
            recs = s.run(f"MATCH (n:`{_safe_label(label)}`) RETURN n AS n").data()
        out = []
        for r in recs:
            n = dict(r["n"]); nid = n.pop("id", None)
            out.append({"id": nid, "props": n})
        return out

    def merge_external_stubs(self, func_ids: Iterable[str]) -> int:
        """external 클러스터 (헌법 VIII, 정답지 구조 1:1) — FUNCTION:EXTERNAL id='mod.mod' 입력.

        생성: `:FUNCTION:EXTERNAL {id}` + `:MODULE:EXTERNAL {id=module,name}` +
        `(module)-[:HAS_MEMBER]->(function)`. module id = func id의 앞 세그먼트.
        """
        items = [{"fid": f, "mid": f.rsplit(".", 1)[0]} for f in func_ids]
        if not items:
            return 0
        with self._session() as s:
            return s.run(
                "UNWIND $items AS it "
                "MERGE (f:FUNCTION:EXTERNAL {id: it.fid}) "
                "MERGE (m:MODULE:EXTERNAL {id: it.mid}) SET m.name = it.mid "
                "MERGE (m)-[:HAS_MEMBER]->(f) "
                "RETURN count(DISTINCT f) AS c", items=items).single()["c"]

    def fetch_node(self, node_id: str) -> dict | None:
        """노드 1개 조회 (context용, 읽기전용) → {id,label,props...} 또는 None."""
        with self._session() as s:
            rec = s.run(
                "MATCH (n {id: $id}) RETURN n AS n, head(labels(n)) AS label",
                id=node_id,
            ).single()
        if rec is None:
            return None
        n = dict(rec["n"])
        n["label"] = rec["label"]
        return n

    def set_semantics(self, node_id: str, props: dict) -> None:
        """노드 의미필드 SET (US1 write용, 빈값 미저장)."""
        p = nonempty(props)
        if not p:
            return
        with self._session() as s:
            s.run("MATCH (n {id: $id}) SET n += $props", id=node_id, props=p).consume()

    def close(self) -> None:
        self._driver.close()
