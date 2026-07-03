"""antlr JSON AST → 뼈대 노드/엣지 + 호출/import 단서 (현행 antlr_json_reader.py 승계·정제).

노드 라벨 = 노드의 antlr type 하나(reader가 node["type"] 직결). Framework(role 디스패치)+
DBMS(제어흐름 트리) 공용. 노드 dict = {label, id, props, _role?, _owner?} — neo4j_store는
label/id/props만 읽고 _role(work_queue)·_owner(엣지 도출)는 reader 내부용.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from skillkit.ids import fqn
from skillkit.ontology import EXT_TO_LANG, role_of
from skillkit.props import join_notes

_DBMS_EXTS = frozenset({"sql", "pks", "pkb", "pls", "ddl"})
_DBMS_VAR_TYPES = frozenset({"PARAMETER", "VARIABLE", "PACKAGE_VARIABLE", "CURSOR_VARIABLE"})
_ROUTINE_LABELS = frozenset({"FUNCTION", "PROCEDURE", "METHOD", "TRIGGER"})


@dataclass
class ParseResult:
    nodes: list[dict] = field(default_factory=list)         # {label,id,props,_role?,_owner?}
    edges: list[dict] = field(default_factory=list)         # {rel_type,from_id,to_id,props?}
    call_sites: list[dict] = field(default_factory=list)    # {call_id,caller_id,call_text,file,line}
    import_refs: list[dict] = field(default_factory=list)   # {name,file,line}
    files_ok: int = 0
    files_failed: int = 0


def _iv(v, default=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _src_path(raw: dict, source_root: Path, json_path: Path) -> str:
    rel = raw.get("filePath") or raw.get("fileName") or json_path.stem
    return str(source_root / rel)


def _file_module_id(file_path: str) -> str:
    parts = Path(file_path).with_suffix("").as_posix().strip("/").split("/")
    return ".".join(p for p in parts if p)


def _folder_package(rel_path: str) -> tuple[str, dict | None]:
    parts = [p for p in Path(rel_path).parent.as_posix().split("/") if p and p != "."]
    if not parts:
        return "", None
    pid = ".".join(parts)
    return pid, {"label": "PACKAGE", "id": pid, "props": {"name": parts[-1]}}


def _clean_signature(sig: str | None) -> str:
    return " ".join(sig.split()) if sig else ""


def _unique_id(base: str, start_line: int, seen: set[str]) -> str:
    if base not in seen:
        seen.add(base)
        return base
    cand = f"{base}:{start_line}"
    n = 2
    while cand in seen:
        cand = f"{base}:{start_line}#{n}"
        n += 1
    seen.add(cand)
    return cand


# ── 노드 빌더 (dict 반환) ──────────────────────────────────────
def _module_node(node: dict, mid: str, name: str, src: str, sl: int, el: int) -> dict:
    return {"label": node["type"], "id": mid, "_role": "module", "props": {
        "name": name, "file_path": src, "start_line": sl, "end_line": el,
        "notes": join_notes(node.get("comment") or "", node.get("annotations") or ""),
    }}


def _code_node(node: dict, fid: str, owner: str, src: str) -> dict:
    sl = _iv(node.get("startLine"))
    label = node["type"]
    return {"label": label, "id": fid, "_owner": owner,
            "_role": "function" if label in _ROUTINE_LABELS else "code", "props": {
        "name": node.get("name") or "", "file_path": src,
        "start_line": sl, "end_line": _iv(node.get("endLine"), sl),
        "return_type": node.get("returnType") or "", "params": node.get("parameters") or "",
        "notes": join_notes(node.get("comment") or "", node.get("annotations") or ""),
    }}


def _var_node(node: dict, vid: str, owner: str, src: str) -> dict:
    sl = _iv(node.get("startLine"))
    return {"label": node["type"], "id": vid, "_owner": owner, "_role": "variable", "props": {
        "name": node.get("name") or "", "file_path": src,
        "start_line": sl, "end_line": _iv(node.get("endLine"), sl),
        "var_type": node.get("variableType") or "", "init_value": node.get("initValue") or "",
        "notes": join_notes(node.get("comment") or "", node.get("annotations") or ""),
    }}


def _const_node(node: dict, cid: str, owner: str, src: str) -> dict:
    sl = _iv(node.get("startLine"))
    return {"label": node["type"], "id": cid, "_owner": owner, "_role": "constant", "props": {
        "name": node.get("name") or "", "file_path": src,
        "start_line": sl, "end_line": _iv(node.get("endLine"), sl),
        "value": node.get("initValue") or "", "var_type": node.get("variableType") or "",
        "notes": join_notes(node.get("comment") or ""),
    }}


def _dtype_node(node: dict, did: str, owner: str, src: str) -> dict:
    sl = _iv(node.get("startLine"))
    return {"label": node["type"], "id": did, "_owner": owner, "_role": "data_type", "props": {
        "name": node.get("name") or "", "file_path": src,
        "start_line": sl, "end_line": _iv(node.get("endLine"), sl),
        "notes": join_notes(node.get("comment") or ""),
    }}


# ── 파일 진입점 ───────────────────────────────────────────────
def read_file(json_path: Path, source_root: Path) -> ParseResult:
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        r = ParseResult(); r.files_failed = 1
        return r
    if not isinstance(raw, dict):
        r = ParseResult(); r.files_failed = 1
        return r
    file_name = raw.get("fileName") or json_path.name
    ext = Path(file_name).suffix.lstrip(".").lower()
    if ext in _DBMS_EXTS:
        res = _read_dbms(raw, source_root, json_path)
    else:
        lang = EXT_TO_LANG.get(ext)
        if lang is None:
            r = ParseResult(); r.files_failed = 1
            return r
        res = _read_framework(raw, lang, source_root, json_path)
    res.files_ok = 1
    return res


# ── Framework ────────────────────────────────────────────────
def _read_framework(raw: dict, lang: str, source_root: Path, json_path: Path) -> ParseResult:
    res = ParseResult()
    src = _src_path(raw, source_root, json_path)
    rel = raw.get("filePath") or raw.get("fileName") or json_path.name
    pkg_id, pkg = _folder_package(rel)
    if pkg is not None:
        res.nodes.append(pkg)
    ctx = {"lang": lang, "package": pkg_id, "src": src, "res": res, "seen": set()}
    if role_of("FILE", lang) == "module":       # c / python file = module
        base_id = _file_module_id(rel)
        res.nodes.append(_module_node(raw, base_id, Path(raw.get("fileName") or json_path.name).stem,
                                      src, 0, 0))
    else:                                        # java: FILE internal, namespace = packageName
        base_id = (raw.get("packageName") or "").strip()
    _walk_framework(raw, ctx, base_id, None)
    _derive_structure_edges(res, pkg_id)
    return res


def _node_id(node: dict, ctx: dict, module_id: str) -> str:
    name = node.get("name") or node.get("type") or ""
    base = f"{module_id}.{name}" if module_id else name
    return _unique_id(base, _iv(node.get("startLine")), ctx["seen"])


def _walk_framework(node: dict, ctx: dict, module_id: str, parent_fid: str | None) -> None:
    for child in node.get("children") or []:
        role = role_of(child.get("type", ""), ctx["lang"])
        if role == "module":
            name = child.get("name") or ""
            sub = f"{module_id}.{name}" if module_id else name
            ctx["res"].nodes.append(_module_node(
                child, sub, name, ctx["src"], _iv(child.get("startLine")), _iv(child.get("endLine"))))
            _walk_framework(child, ctx, sub, parent_fid)
        elif role == "function":
            fid = _node_id(child, ctx, module_id)
            ctx["res"].nodes.append(_code_node(child, fid, module_id, ctx["src"]))
            if parent_fid is not None:
                ctx["res"].edges.append({"rel_type": "PARENT_OF", "from_id": parent_fid, "to_id": fid})
            _walk_framework(child, ctx, module_id, fid)
        elif role == "variable":
            ctx["res"].nodes.append(_var_node(child, _node_id(child, ctx, module_id), module_id, ctx["src"]))
        elif role == "constant":
            ctx["res"].nodes.append(_const_node(child, _node_id(child, ctx, module_id), module_id, ctx["src"]))
        elif role == "data_type":
            did = _node_id(child, ctx, module_id)
            ctx["res"].nodes.append(_dtype_node(child, did, module_id, ctx["src"]))
            for m in child.get("children") or []:
                if role_of(m.get("type", ""), ctx["lang"]) == "variable":
                    vid = _node_id(m, ctx, module_id)
                    ctx["res"].nodes.append(_var_node(m, vid, module_id, ctx["src"]))
                    ctx["res"].edges.append({"rel_type": "HAS_MEMBER", "from_id": did, "to_id": vid})
        elif role == "internal":
            _collect_internal(child, ctx["src"], ctx["res"], parent_fid)
            if child.get("type", "") == "FUNCTION_CALL":
                _walk_framework(child, ctx, module_id, parent_fid)   # 중첩 호출 같은 caller


def _collect_internal(node: dict, src: str, res: ParseResult, parent_fid: str | None) -> None:
    ctype = node.get("type", "")
    sl = _iv(node.get("startLine"))
    if ctype == "FUNCTION_CALL" and parent_fid is not None:
        res.call_sites.append({"call_id": f"{parent_fid}:{sl}:{len(res.call_sites)}",
                               "caller_id": parent_fid, "call_text": node.get("name") or "",
                               "file": src, "line": sl})
    elif ctype in ("INCLUDE", "IMPORT"):
        res.import_refs.append({"name": node.get("name") or "", "file": src, "line": sl})


# ── DBMS (제어흐름 트리 + NEXT) ───────────────────────────────
def _read_dbms(raw: dict, source_root: Path, json_path: Path) -> ParseResult:
    res = ParseResult()
    src = _src_path(raw, source_root, json_path)
    stem = Path(raw.get("fileName") or json_path.name).stem
    rel = raw.get("filePath") or raw.get("fileName") or json_path.name
    pkg_id, pkg = _folder_package(rel)
    if pkg is not None:
        res.nodes.append(pkg)
    res.nodes.append(_module_node(raw, stem, stem, src, 0, 0))
    ctx = {"stem": stem, "package": pkg_id, "src": src, "res": res, "seen": set()}
    _walk_dbms_siblings(raw.get("children"), ctx, None)
    _derive_structure_edges(res, pkg_id)
    return res


def _walk_dbms_siblings(children, ctx: dict, parent_id: str | None) -> None:
    prev = None
    for child in children or []:
        cur = _walk_dbms(child, ctx, parent_id)
        if cur is None:
            continue
        if prev is not None:
            ctx["res"].edges.append({"rel_type": "NEXT", "from_id": prev, "to_id": cur})
        prev = cur


def _walk_dbms(node: dict, ctx: dict, parent_id: str | None) -> str | None:
    ntype = node.get("type", "")
    sl = _iv(node.get("startLine"))
    if ntype in _DBMS_VAR_TYPES:
        vid = _unique_id(f"{ctx['stem']}.{node.get('name') or ntype}", sl, ctx["seen"])
        ctx["res"].nodes.append(_var_node(node, vid, ctx["stem"], ctx["src"]))
        return None
    if ntype == "CONSTANT_FIELD":
        cid = _unique_id(f"{ctx['stem']}.{node.get('name') or ntype}", sl, ctx["seen"])
        ctx["res"].nodes.append(_const_node(node, cid, ctx["stem"], ctx["src"]))
        return None
    name = node.get("name") or ntype
    base = f"{ctx['stem']}:{name}:{sl}" if parent_id is None else f"{parent_id}:{ntype}:{sl}"
    fid = _unique_id(base, sl, ctx["seen"])
    ctx["res"].nodes.append(_code_node(node, fid, ctx["stem"], ctx["src"]))
    if parent_id is not None:
        ctx["res"].edges.append({"rel_type": "PARENT_OF", "from_id": parent_id, "to_id": fid})
    _walk_dbms_siblings(node.get("children"), ctx, fid)
    return fid


# ── 구조 엣지 도출 (HAS_MEMBER / BELONGS_TO) ──────────────────
def _derive_structure_edges(res: ParseResult, package_id: str) -> None:
    member_ids: set[str] = set()
    for n in res.nodes:
        role = n.get("_role")
        owner = n.get("_owner")
        if role == "function" and owner:
            res.edges.append({"rel_type": "HAS_MEMBER", "from_id": owner, "to_id": n["id"]})
            member_ids.add(n["id"])
    for n in res.nodes:
        if n.get("_role") in ("variable", "constant") and n.get("_owner") and n["id"] not in member_ids:
            res.edges.append({"rel_type": "HAS_MEMBER", "from_id": n["_owner"], "to_id": n["id"]})
    if package_id:
        for n in res.nodes:
            if n.get("_role") == "module":
                res.edges.append({"rel_type": "BELONGS_TO", "from_id": n["id"], "to_id": package_id})
