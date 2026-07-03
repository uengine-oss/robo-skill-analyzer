"""skillkit CLI — Bash 번들 진입점 (MCP 아님). `python skillkit/cli.py <subcmd>`.

stdout = 매니페스트/컨텍스트/요약 JSON만(큰 AST 미포함). Neo4j 접속 = env NEO4J_*(기본 skill).
throwaway 가드는 GraphStore가 강제. Windows cp949 콘솔 대비 utf-8 강제.

서브커맨드: skeleton(뼈대) · context(노드 조회, 읽기전용) · write(의미 저장+emit+usage로그) ·
usage(세션 JSONL에서 노드별 cache_read 집계).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skillkit.ndjson import NDJSONSink            # noqa: E402
from skillkit.neo4j_store import GraphStore, ThrowawayGuardError  # noqa: E402
from skillkit import ast_reader, call_classify, ddl as ddl_mod, regex_link, scan_profile  # noqa: E402

# write가 처리 node_id+timestamp를 남기는 로그 (usage가 세션 JSONL과 타임스탬프 조인).
_USAGE_LOG = "run.usage.log"


def _store() -> GraphStore:
    return GraphStore(
        uri=os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
        user=os.environ.get("NEO4J_USER", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
        database=os.environ.get("NEO4J_DATABASE", "skill"),
    )


def _emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False))


def _read_source(path: str) -> list[str]:
    for enc in ("utf-8", "cp949"):
        try:
            return Path(path).read_text(encoding=enc).splitlines()
        except UnicodeDecodeError:
            continue
        except OSError:
            return []
    return []


def cmd_skeleton(args) -> int:
    from skillkit import skeleton
    store = _store()
    try:
        sink = NDJSONSink(args.ndjson)
        manifest = skeleton.run(Path(args.analysis_dir), Path(args.source_root),
                                store, sink, wipe=args.wipe)
        sink.close()
        _emit(manifest)
        return 0
    finally:
        store.close()


def cmd_context(args) -> int:
    """노드 1개 컨텍스트 (읽기전용, 메인 미누적)."""
    store = _store()
    try:
        n = store.fetch_node(args.node_id)
        if n is None:
            print(f"ERROR: node not found: {args.node_id}", file=sys.stderr)
            return 1
        sl = int(n.get("start_line") or 0)
        el = int(n.get("end_line") or sl)
        body = ""
        if n.get("file_path") and sl:
            lines = _read_source(n["file_path"])
            body = "\n".join(lines[max(sl - 1, 0):el])
        sig = n.get("name") or ""
        if n.get("params"):
            sig = f"{n.get('return_type','')} {sig}({n['params']})".strip()
        _emit({"id": n["id"], "label": n["label"], "signature": sig,
               "file_path": n.get("file_path", ""), "start_line": sl, "end_line": el,
               "code_body": body})
        return 0
    finally:
        store.close()


def cmd_write(args) -> int:
    """의미 결과 저장 + NDJSON emit + usage 로그(node_id,ts)."""
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    store = _store()
    try:
        # 이 spec 최소형: summary 한 필드만 (T020 경계).
        store.set_semantics(args.node_id, {"summary": result.get("summary", "")})
        n = store.fetch_node(args.node_id)
        sink = NDJSONSink(args.ndjson)
        if n is not None:
            sink.node_event(label=n["label"], node_id=args.node_id,
                            props={"summary": result.get("summary", "")})
        sink.close()
        # per-node 매핑용 로그 — 순서 아닌 타임스탬프 조인.
        with open(_USAGE_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"node_id": args.node_id, "ts": time.time()}) + "\n")
        _emit({"node_id": args.node_id, "saved": True})
        return 0
    finally:
        store.close()


def _find_session_jsonl(session_id: str | None) -> Path | None:
    """세션 JSONL 동적 탐색 (하드코딩 금지). --session-id 우선, 없으면 가장 최근 수정."""
    base = Path.home() / ".claude" / "projects"
    if not base.is_dir():
        return None
    candidates = list(base.rglob("*.jsonl"))
    if session_id:
        for c in candidates:
            if c.stem == session_id:
                return c
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime, default=None)


def _load_turn_usages(jsonl: Path) -> list[tuple[float, dict]]:
    """세션 JSONL → [(epoch_ts, usage)] assistant 턴만 (타임스탬프 오름차순)."""
    import datetime
    out: list[tuple[float, dict]] = []
    with jsonl.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = o.get("message") if isinstance(o.get("message"), dict) else None
            u = (msg or {}).get("usage")
            if not isinstance(u, dict) or "cache_read_input_tokens" not in u:
                continue
            ts = o.get("timestamp")
            try:
                epoch = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() if ts else 0.0
            except Exception:
                epoch = 0.0
            out.append((epoch, u))
    out.sort(key=lambda x: x[0])
    return out


def cmd_usage(args) -> int:
    """세션 JSONL에서 노드별 cache_read 집계 (write 로그와 타임스탬프 조인)."""
    jsonl = _find_session_jsonl(args.session_id)
    if jsonl is None:
        print("ERROR: session jsonl not found", file=sys.stderr)
        return 1
    turns = _load_turn_usages(jsonl)
    # write 로그 (node_id, ts). 각 노드 분석 턴 = write 직전의 assistant 턴.
    log = Path(args.usage_log or _USAGE_LOG)
    entries = []
    if log.is_file():
        for line in log.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))
    nodes = []
    for e in entries:
        wts = e["ts"]
        # write ts 이전의 마지막 assistant 턴 = 그 노드의 분석 턴.
        prev = [t for t in turns if t[0] <= wts]
        u = prev[-1][1] if prev else (turns[-1][1] if turns else {})
        nodes.append({
            "node_id": e["node_id"],
            "cache_read": u.get("cache_read_input_tokens", 0),
            "cache_creation": u.get("cache_creation_input_tokens", 0),
            "input": u.get("input_tokens", 0),
            "output": u.get("output_tokens", 0),
        })
    warmed = nodes[0]["node_id"] if nodes else None
    rest = nodes[1:] if len(nodes) > 1 else []
    all_hit = bool(rest) and all(n["cache_read"] > 0 for n in rest)
    _emit({"session": jsonl.stem, "node_count": len(nodes),
           "warmed_node": warmed, "rest_count": len(rest),
           "rest_cache_read_gt0": sum(1 for n in rest if n["cache_read"] > 0),
           "all_hit": all_hit, "nodes": nodes})
    return 0


def _read_ast(analysis_dir: str, source_root: str):
    """analysis-dir의 AST JSON 전부 → (code_nodes, call_sites) via ast_reader (결정론)."""
    src = Path(source_root)
    code_nodes, call_sites = [], []
    for jf in sorted(Path(analysis_dir).glob("*.json")):
        r = ast_reader.read_file(jf, src)
        code_nodes += [n for n in r.nodes if n.get("_role") in ("function", "code")]
        call_sites += r.call_sites
    return code_nodes, call_sites


def cmd_ddl(args) -> int:
    """DDL 적재 (FR-010) — data/ddl → TABLE/COLUMN/SCHEMA + HAS_COLUMN/FK/BELONGS_TO."""
    res = ddl_mod.parse_ddl_dir(Path(args.ddl_dir), db=args.db or "")
    store = _store()
    try:
        sink = NDJSONSink(args.ndjson)
        n = store.merge_nodes(res.nodes)
        e = store.merge_edges(res.edges)
        for node in res.nodes:
            sink.node_event(label=node["label"], node_id=node["id"], props=node.get("props") or {})
        for edge in res.edges:
            sink.relationship_event(edge["rel_type"], edge["from_id"], edge["to_id"], edge.get("props"))
        sink.close()
        _emit({"nodes": n, "edges": e, "tables": sum(1 for x in res.nodes if x["label"] == "TABLE"),
               "columns": sum(1 for x in res.nodes if x["label"] == "COLUMN"),
               "files_ok": res.files_ok, "files_failed": res.files_failed, "db": args.db or ""})
        return 0
    finally:
        store.close()


def cmd_scan_verify(args) -> int:
    """scan-verify (FR-006) — 후보 정규식 dry-run 리포트. ★write 없음(regex_link에 write 수단 없음).

    --op-mappings(JSON, 예 '[{"token":"i","op":"INSERT"}]')를 주면 token인식률이 실측된다 —
    자기보정 루프가 인식률을 보고 op_token 그룹을 교정하려면 이 경로가 이어져야 한다(빈 배열이면 0%).
    """
    op_mappings = json.loads(args.op_mappings) if args.op_mappings else []
    ddl_transform = json.loads(args.ddl_transform) if args.ddl_transform else \
        {"ddl_naming_rule": "as_is", "fallback_prefixes": []}
    code_nodes, _ = _read_ast(args.analysis_dir, args.source_root)
    store = _store()
    try:
        tables = store.fetch_nodes_by_label("TABLE")
    finally:
        store.close()
    print(regex_link.verify_report(args.call_regex, op_mappings, ddl_transform,
                                   code_nodes, tables, Path(args.source_root)))
    return 0


def cmd_link(args) -> int:
    """link (FR-011·013) — 프로파일 적용: CALLS + READS/WRITES write + NDJSON. ★write는 여기만."""
    profile = scan_profile.load(Path(args.profile))
    code_nodes, call_sites = _read_ast(args.analysis_dir, args.source_root)
    store = _store()
    try:
        tables = store.fetch_nodes_by_label("TABLE")
        cc = call_classify.classify_call_sites(
            call_sites, code_nodes, profile.get("framework_runtime_functions") or [],
            profile.get("call_wrappers") or [])
        out = regex_link.link(profile.get("table_access_patterns") or [],
                              profile.get("ddl_transform") or {}, code_nodes, tables,
                              Path(args.source_root))
        store.merge_external_stubs(cc.external_ids)   # external CALLS 대상 stub 먼저(엣지 MATCH용)
        all_edges = cc.edges + out.edges
        written = store.merge_edges(all_edges)
        sink = NDJSONSink(args.ndjson)
        for e in all_edges:
            sink.relationship_event(e["rel_type"], e["from_id"], e["to_id"], e.get("props"))
        sink.close()
        result = {"calls_internal": sum(1 for e in cc.edges if e["props"]["scope"] == "internal"),
                  "calls_external": sum(1 for e in cc.edges if e["props"]["scope"] == "external"),
                  "external_stubs": len(cc.external_ids),
                  "reads": sum(1 for e in out.edges if e["rel_type"] == "READS"),
                  "writes": sum(1 for e in out.edges if e["rel_type"] == "WRITES"),
                  "unresolved": len(out.unresolved),
                  "dropped_stdlib": cc.dropped_stdlib, "dropped_framework": cc.dropped_framework,
                  "wrapper_unresolved": cc.wrapper_unresolved, "edges_written_deduped": written}
        # 잔여 진전 판정 (T015) — case_id 집합 diff를 CLI가 계산, verdict만 리턴(집합은 디스크,
        # Claude 컨텍스트에 안 올림 = offload 보존 + 카운트 동률 오판 방지 동시).
        if args.residual_state:
            p = Path(args.residual_state)
            cur = {u["case_id"] for u in out.unresolved}
            prev = set(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None
            result["residual"] = {
                "resolved": len(prev - cur) if prev is not None else 0,
                "new": len(cur - prev) if prev is not None else len(cur),
                "no_improvement": prev is not None and prev == cur,  # 집합 불변 = 진전 0
                "unresolved_count": len(cur)}
            p.write_text(json.dumps(sorted(cur), ensure_ascii=False), encoding="utf-8")
        _emit(result)
        return 0
    finally:
        store.close()


def main() -> int:
    p = argparse.ArgumentParser(prog="skillkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    sk = sub.add_parser("skeleton")
    sk.add_argument("--analysis-dir", required=True)
    sk.add_argument("--source-root", required=True)
    sk.add_argument("--wipe", action="store_true")
    sk.add_argument("--ndjson", default=None)
    sk.set_defaults(func=cmd_skeleton)

    ct = sub.add_parser("context")
    ct.add_argument("node_id")
    ct.set_defaults(func=cmd_context)

    wr = sub.add_parser("write")
    wr.add_argument("node_id")
    wr.add_argument("result")
    wr.add_argument("--ndjson", default=None)
    wr.set_defaults(func=cmd_write)

    us = sub.add_parser("usage")
    us.add_argument("--session-id", default=None)
    us.add_argument("--usage-log", default=None)
    us.set_defaults(func=cmd_usage)

    dl = sub.add_parser("ddl")
    dl.add_argument("--ddl-dir", dest="ddl_dir", required=True)
    dl.add_argument("--db", default="")
    dl.add_argument("--ndjson", default=None)
    dl.set_defaults(func=cmd_ddl)

    sv = sub.add_parser("scan-verify")
    sv.add_argument("call_regex")
    sv.add_argument("--analysis-dir", dest="analysis_dir", required=True)
    sv.add_argument("--source-root", dest="source_root", required=True)
    sv.add_argument("--op-mappings", dest="op_mappings", default=None, help='JSON [{"token","op"}]')
    sv.add_argument("--ddl-transform", dest="ddl_transform", default=None, help="JSON ddl_transform")
    sv.set_defaults(func=cmd_scan_verify)

    lk = sub.add_parser("link")
    lk.add_argument("--profile", required=True)
    lk.add_argument("--analysis-dir", dest="analysis_dir", required=True)
    lk.add_argument("--source-root", dest="source_root", required=True)
    lk.add_argument("--ndjson", default=None)
    lk.add_argument("--residual-state", dest="residual_state", default=None,
                    help="잔여 case_id 집합 상태파일 — 라운드 간 진전(no_improvement) CLI 계산")
    lk.set_defaults(func=cmd_link)

    args = p.parse_args()
    try:
        return args.func(args)
    except ThrowawayGuardError as e:
        print(f"THROWAWAY_GUARD: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
