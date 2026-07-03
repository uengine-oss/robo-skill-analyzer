"""REFERENCES / INIT_BY — 결정론 식별자 매칭 (현행 reference_linker.py 승계·정제).

antlr에 "변수 참조" 노드가 없으므로 본문 텍스트의 식별자를 Variable/Constant 이름과 매칭.
LLM 0. Pass1(같은 모듈) + Pass2(모듈 너머 — import/#include 신호). 주석·문자열 제거 후 토큰 일치.

입력 = ast_reader 노드 dict 목록(_owner/_role/props 보유) + import_refs. 출력 = 엣지 dict 목록.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from skillkit.ontology import EXT_TO_LANG

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_QUALIFIED = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)")
_STRING = re.compile(r'"(?:\\.|[^"\\])*"' + r"|'(?:\\.|[^'\\])*'")
_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*|#[^\n]*")
_C_QUOTED = re.compile(r'^"([^"]+)"')


class _Cache:
    def __init__(self):
        self._c: dict[str, list[str]] = {}

    def lines(self, path: str) -> list[str]:
        if path not in self._c:
            for enc in ("utf-8", "cp949"):
                try:
                    self._c[path] = Path(path).read_text(encoding=enc).splitlines()
                    break
                except (UnicodeDecodeError,):
                    continue
                except OSError:
                    self._c[path] = []
                    break
            else:
                self._c[path] = []
        return self._c[path]


def _strip(text: str) -> str:
    return _COMMENT.sub(" ", _STRING.sub(" ", text))


def link_references(nodes: list[dict], import_refs: list[dict]) -> list[dict]:
    """→ [{rel_type: REFERENCES|INIT_BY, from_id, to_id, props:{evidence_line?}}]."""
    code = [n for n in nodes if n.get("_role") in ("function", "code")]
    varconst = [n for n in nodes if n.get("_role") in ("variable", "constant")]

    # owner_id → {name: [(id,label)]}
    targets: dict[str, dict[str, list[tuple[str, str]]]] = defaultdict(lambda: defaultdict(list))
    for n in varconst:
        nm = n["props"].get("name")
        if nm:
            targets[n["_owner"]][nm].append((n["id"], n["label"]))

    # 파일→owner, basename→owner (Pass2 환원)
    by_path: dict[str, set[str]] = defaultdict(set)
    by_base: dict[str, set[str]] = defaultdict(set)
    for n in varconst:
        fp = (n["props"].get("file_path") or "").replace("\\", "/")
        if fp:
            by_path[fp].add(n["_owner"]); by_base[fp.rsplit("/", 1)[-1]].add(n["_owner"])

    scopes = _build_scopes(import_refs, targets, by_path, by_base)
    cache = _Cache()
    out: list[dict] = []
    out += _link_bodies(code, targets, scopes, cache)
    out += _link_inits(varconst, targets, scopes)
    return out


def _lang_of(fp: str) -> str | None:
    return EXT_TO_LANG.get(Path(fp).suffix.lstrip(".").lower())


def _build_scopes(import_refs, targets, by_path, by_base) -> dict[str, dict]:
    imports_by_file: dict[str, list[str]] = defaultdict(list)
    for ref in import_refs:
        nm = (ref.get("name") or "").strip(); f = ref.get("file") or ""
        if nm and f:
            imports_by_file[f].append(nm)
    scopes: dict[str, dict] = {}
    for f, names in imports_by_file.items():
        lang = _lang_of(f)
        if lang == "c":
            scopes[f] = {"lang": "c", "c_names": _c_names(names, by_base, targets)}
        elif lang in ("java", "python"):
            # 간이 Pass2: import 토큰의 마지막 세그먼트를 소유자로, 그 모듈 타깃 맨이름 매칭
            owner: dict[str, list[str]] = defaultdict(list)
            for nm in names:
                simple = nm.replace(";", "").strip().rsplit(".", 1)[-1].split()[-1]
                for mid in targets:
                    if mid.rsplit(".", 1)[-1] == simple:
                        owner[simple].append(mid)
            scopes[f] = {"lang": lang, "owner": dict(owner)}
    return scopes


def _c_names(names, by_base, targets) -> dict[str, list[tuple[str, str]]]:
    header_mids: set[str] = set()
    for nm in names:
        m = _C_QUOTED.match(nm)
        if m:
            header = m.group(1).replace("\\", "/").rsplit("/", 1)[-1]
            header_mids |= by_base.get(header, set())
    merged: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for mid in header_mids:
        for ident, entries in targets.get(mid, {}).items():
            merged[ident].extend(entries)
    return dict(merged)


def _bare_hits(text, names, seen) -> list[tuple[str, str]]:
    hits = []
    for tok in sorted(set(_IDENT.findall(text))):
        for nid, lbl in names.get(tok, ()):
            if nid not in seen:
                seen.add(nid); hits.append((nid, lbl))
    return hits


def _pass2_hits(text, scope, targets, seen) -> list[tuple[str, str]]:
    if scope.get("lang") == "c":
        return _bare_hits(text, scope.get("c_names", {}), seen)
    hits = []
    owner = scope.get("owner", {})
    for own, member in _QUALIFIED.findall(text):
        for mid in owner.get(own, ()):
            for nid, lbl in targets.get(mid, {}).get(member, ()):
                if nid not in seen:
                    seen.add(nid); hits.append((nid, lbl))
    return hits


def _link_bodies(code, targets, scopes, cache) -> list[dict]:
    out = []
    for fn in code:
        own = targets.get(fn.get("_owner")) or {}
        scope = scopes.get(fn["props"].get("file_path"))
        if not own and scope is None:
            continue
        lines = cache.lines(fn["props"].get("file_path") or "")
        start = max(fn["props"].get("start_line", 1) - 1, 0)
        end = fn["props"].get("end_line") or start + 1
        seen: set[str] = set()
        for off, raw in enumerate(lines[start:end]):
            text = _strip(raw); ev = start + off + 1
            for tid, _ in _bare_hits(text, own, seen):
                out.append({"rel_type": "REFERENCES", "from_id": fn["id"], "to_id": tid,
                            "props": {"evidence_line": ev}})
            if scope is not None:
                for tid, _ in _pass2_hits(text, scope, targets, seen):
                    out.append({"rel_type": "REFERENCES", "from_id": fn["id"], "to_id": tid,
                                "props": {"evidence_line": ev}})
    return out


def _link_inits(varconst, targets, scopes) -> list[dict]:
    out = []
    for n in varconst:
        init = n["props"].get("init_value") or n["props"].get("value") or ""
        if not init:
            continue
        text = _strip(init)
        own = targets.get(n.get("_owner")) or {}
        scope = scopes.get(n["props"].get("file_path"))
        seen: set[str] = {n["id"]}
        hits = _bare_hits(text, own, seen)
        if scope is not None:
            hits += _pass2_hits(text, scope, targets, seen)
        for sid, _ in hits:
            out.append({"rel_type": "INIT_BY", "from_id": n["id"], "to_id": sid})
    return out
