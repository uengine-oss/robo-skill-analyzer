"""뼈대 적재 — antlr JSON 디렉토리 전체 → Neo4j 뼈대 + 매니페스트 (한 번의 배치).

FR-001/002/004: 대상 전체 배치, 파일 실패 격리, 큰 AST는 컨텍스트에 안 올리고 매니페스트만.
(contracts/cli-contract.md `skeleton`)
"""
from __future__ import annotations

from pathlib import Path

from skillkit import ast_reader, reference_linker
from skillkit.ndjson import NDJSONSink
from skillkit.neo4j_store import GraphStore


def run(analysis_dir: Path, source_root: Path, store: GraphStore,
        sink: NDJSONSink, wipe: bool = False) -> dict:
    sink.phase_event("start", step="skeleton")
    if wipe:
        store.wipe()
    store.ensure_schema()

    nodes: dict[str, dict] = {}          # id → node (dedup, 파일 간 PACKAGE 등 중복 흡수)
    edges: list[dict] = []
    import_refs: list[dict] = []
    files_ok = files_failed = 0

    for jp in sorted(Path(analysis_dir).rglob("*.json")):
        if not jp.is_file():
            continue
        r = ast_reader.read_file(jp, Path(source_root))
        files_ok += r.files_ok
        files_failed += r.files_failed
        for n in r.nodes:
            nodes.setdefault(n["id"], n)
        edges.extend(r.edges)
        import_refs.extend(r.import_refs)

    # REFERENCES / INIT_BY — 전 파일 노드가 모인 뒤 결정론 매칭.
    edges.extend(reference_linker.link_references(list(nodes.values()), import_refs))

    node_list = list(nodes.values())
    n_written = store.merge_nodes(node_list)
    e_written = store.merge_edges(edges)

    # NDJSON 라이브 스트림 (현행 형식).
    for n in node_list:
        sink.node_event(label=n["label"], node_id=n["id"], props=n["props"])
    for e in edges:
        sink.relationship_event(rel_type=e["rel_type"], from_id=e["from_id"],
                                to_id=e["to_id"], props=e.get("props"))

    work_queue = [n["id"] for n in node_list if n.get("_role") == "function"]
    sink.phase_event("node_done", step="skeleton", nodes=n_written, edges=e_written)
    sink.message(f"뼈대 적재 완료 - 노드 {n_written}, 엣지 {e_written}, 분석대상 함수 {len(work_queue)}")

    return {
        "nodes": n_written, "edges": e_written,
        "functions": len(work_queue), "work_queue": work_queue,
        "files_ok": files_ok, "files_failed": files_failed,
        "db": store._db,
    }
