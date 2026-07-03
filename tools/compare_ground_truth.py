"""정답지 대조 — 순수 skill 결과 DB vs 레거시 analyzer 결과 DB(양방향 차집합).

목적: skillkit가 만든 그래프(기본 DB `skill`)를 레거시 analyzer가 같은 소스로
분석해둔 정답지 DB(기본 `neo4j`)와 대조한다. "얼추 맞음"이 아니라
노드 라벨 수·엣지 타입 수·엔티티 id 집합의 양방향 차집합까지 실측한다.

- 구조(스펙 002 담당): 일치해야 함.
- 링킹(스펙 003): CALLS·READS·WRITES가 정답지와 얼마나 겹치는지 = 링킹 품질 실측.
- 차이가 나면 "미구현 기능"으로 설명되는지 사람이 판단(원인불명 불일치 0이 목표).

★entity 소속 판정(T017 보정): id 접두어만으로는 **접두어 없는 external stub**(예: 암호화 모듈
`zngmmcap50000`)이 빠진다 — 다른 프레임워크·external 많은 대상에선 external 대조가 샌다.
그래서 entity 노드집합 = {id에 entity 포함} ∪ {그에 2홉 내로 연결된 :EXTERNAL stub}. 이래야
prefix 없는 external 클러스터(MODULE/FUNCTION:EXTERNAL)도 노드·엣지 대조에 포함된다.

읽기 전용(write 없음) — throwaway 가드와 무관하게 정답지 DB도 안전하게 읽는다.

사용:
    python tools/compare_ground_truth.py --entity zapamcom
    python tools/compare_ground_truth.py --result-db skill --truth-db neo4j --entity zapamcom \
        --edge CALLS --edge READS --edge WRITES   # 003: 특정 엣지 id쌍 차집합
"""
from __future__ import annotations

import argparse
import os
import sys

from neo4j import GraphDatabase

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _driver():
    return GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.environ.get("NEO4J_USER", "neo4j"),
              os.environ.get("NEO4J_PASSWORD", "")),
    )


def entity_ids(sess, entity):
    """entity 노드집합 = {id에 entity 포함} ∪ {2홉 내 연결된 :EXTERNAL stub}. None=전체.

    external stub(module/function)은 entity 접두어가 없어도 entity 노드에서 CALLS·HAS_MEMBER로
    도달되므로 포함 — prefix 없는 external도 대조에 새지 않게 한다.
    """
    if not entity:
        return None
    q = ("MATCH (n) WHERE toString(n.id) CONTAINS $e WITH collect(n.id) AS base "
         "OPTIONAL MATCH (x:EXTERNAL) "
         "WHERE EXISTS { MATCH (x)-[*1..2]-(y) WHERE toString(y.id) CONTAINS $e } "
         "WITH base, collect(DISTINCT x.id) AS ext "
         "RETURN base + ext AS ids")
    rec = sess.run(q, e=entity).single()
    return {i for i in (rec["ids"] if rec else []) if i is not None}


def _in(var, ids):
    return "true" if ids is None else f"{var}.id IN $ids"


def node_label_counts(sess, ids):
    q = (f"MATCH (n) WHERE {_in('n', ids)} "
         "UNWIND labels(n) AS l RETURN l AS label, count(*) AS c ORDER BY c DESC")
    return {r["label"]: r["c"] for r in sess.run(q, ids=list(ids) if ids else None)}


def edge_type_counts(sess, ids):
    q = (f"MATCH (a)-[r]->(b) WHERE {_in('a', ids)} OR {_in('b', ids)} "
         "RETURN type(r) AS t, count(*) AS c ORDER BY c DESC")
    return {r["t"]: r["c"] for r in sess.run(q, ids=list(ids) if ids else None)}


def label_id_set(sess, label, ids):
    q = f"MATCH (n:{label}) WHERE {_in('n', ids)} RETURN n.id AS id"
    return {r["id"] for r in sess.run(q, ids=list(ids) if ids else None)}


def edge_pair_set(sess, rel, ids):
    q = (f"MATCH (a)-[r:{rel}]->(b) WHERE {_in('a', ids)} OR {_in('b', ids)} "
         "RETURN a.id AS f, b.id AS t")
    return {(r["f"], r["t"]) for r in sess.run(q, ids=list(ids) if ids else None)}


def _diff_table(name, result, truth):
    keys = sorted(set(result) | set(truth), key=lambda k: -(max(result.get(k, 0), truth.get(k, 0))))
    print(f"\n=== {name} (result / truth / 판정) ===")
    for k in keys:
        r, t = result.get(k, 0), truth.get(k, 0)
        print(f"  {k:<22} {r:>6} / {t:>6}  {'OK' if r == t else 'DIFF'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result-db", default=os.environ.get("NEO4J_DATABASE", "skill"))
    ap.add_argument("--truth-db", default="neo4j")
    ap.add_argument("--entity", default=None, help="id에 이 문자열 포함 + 연결된 external(예: zapamcom)")
    ap.add_argument("--label", action="append", default=[], help="이 라벨의 id 집합 양방향 차집합")
    ap.add_argument("--edge", action="append", default=[], help="이 엣지의 (from,to) id쌍 양방향 차집합")
    args = ap.parse_args()

    d = _driver()
    try:
        with d.session(database=args.result_db) as rs, d.session(database=args.truth_db) as ts:
            r_ids, t_ids = entity_ids(rs, args.entity), entity_ids(ts, args.entity)
            _diff_table("노드 라벨 수", node_label_counts(rs, r_ids), node_label_counts(ts, t_ids))
            _diff_table("엣지 타입 수", edge_type_counts(rs, r_ids), edge_type_counts(ts, t_ids))
            for lb in args.label:
                r, t = label_id_set(rs, lb, r_ids), label_id_set(ts, lb, t_ids)
                print(f"\n--- 라벨 {lb} id 집합: result={len(r)} truth={len(t)} ---")
                print(f"  result에만: {sorted(r - t)}")
                print(f"  truth에만 : {sorted(t - r)}")
            for rel in args.edge:
                r, t = edge_pair_set(rs, rel, r_ids), edge_pair_set(ts, rel, t_ids)
                inter = r & t
                print(f"\n--- 엣지 {rel} (from,to)쌍: result={len(r)} truth={len(t)} 교집합={len(inter)} ---")
                print(f"  정확도(truth 대비 겹침): {len(inter)}/{len(t)}" if t else "  truth 0")
                print(f"  result에만(과다): {len(r - t)}  truth에만(누락): {len(t - r)}")
        return 0
    finally:
        d.close()


if __name__ == "__main__":
    raise SystemExit(main())
