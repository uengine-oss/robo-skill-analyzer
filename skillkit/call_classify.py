"""호출 분류 — 결정론 5순위 → CALLS 엣지. 원본 shared/lang/call_classifier.py 승계.

5순위(미해결 없음): internal(프로젝트 루틴) → wrapper(인자 추출 재분류) → stdlib 드롭 →
framework 드롭(glob) → external. LLM 0.

★★ verify 비대칭(FR-012·plan #1): **call 분류엔 자기보정 verify 루프가 없다.**
- 테이블 R/W(regex_link)는 정규식이 **불확실**하므로 `scan-verify` 자기보정 루프를 돈다.
- call 분류는 scan 프로파일(`framework_runtime_functions` glob · `call_wrappers` · stdlib 목록)이
  **곧 판정 근거**라 refine할 게 없다 — 5순위는 그 목록만 있으면 결정론이다.
- 따라서 call 분류의 "검증"은 verify 루프가 아니라 **FR-012(프로파일 선고정) + 대조 스크립트
  근거 요구(compare_ground_truth.py)**로 대체된다. "call 분류는 왜 verify 안 하냐 = 검증 빠진 것"이
  아니라, 판정 근거(프로파일)가 발견 시점에 이미 고정됐기 때문이다.
"""
from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

from skillkit.ids import fqn
from skillkit.ontology import EXT_TO_LANG

_STDLIB_DIR = Path(__file__).resolve().parent / "stdlib"
_ID_SUFFIX = re.compile(r":\d+(?:#\d+)?$")


@dataclass
class CallClassifyResult:
    edges: list[dict] = field(default_factory=list)      # {rel_type:"CALLS",from_id,to_id,props:{scope}}
    external_ids: set = field(default_factory=set)        # external callee id(cli link이 stub 생성)
    dropped_stdlib: int = 0
    dropped_framework: int = 0
    dropped_incomplete: int = 0
    wrapper_unresolved: int = 0


@lru_cache(maxsize=None)
def _stdlib_set(lang: str) -> frozenset:
    path = _STDLIB_DIR / f"{lang}_stdlib.json"
    if not path.is_file():
        return frozenset()
    return frozenset(json.loads(path.read_text(encoding="utf-8")))


def _lang_of(file_path: str) -> str:
    return EXT_TO_LANG.get(Path(file_path).suffix.lstrip(".").lower(), "")


def _bare_name(node_id: str) -> str:
    return _ID_SUFFIX.sub("", node_id).rsplit(".", 1)[-1]


def _should_drop_framework(name: str, globs: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, pat) for pat in globs)


def _wrapper_arg_pattern(wrapper: str, callee_from: str) -> Optional[re.Pattern]:
    w = re.escape(wrapper)
    if callee_from == "first_arg_string":
        return re.compile(rf'{w}\s*\(\s*"([^"]+)"')
    if callee_from == "first_arg_identifier":
        return re.compile(rf"{w}\s*\(\s*([A-Za-z_]\w*)")
    return None


def _read_line(file_cache: dict, file_path: str, line: int) -> Optional[str]:
    if file_path not in file_cache:
        try:
            file_cache[file_path] = Path(file_path).read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            file_cache[file_path] = []
    lines = file_cache[file_path]
    return lines[line - 1] if 1 <= line <= len(lines) else None


def classify_call_sites(
    call_sites: list[dict],
    code_nodes: list[dict],
    framework_globs: Iterable[str] = (),
    wrappers: Iterable[dict] = (),
) -> CallClassifyResult:
    """call_sites → CALLS 엣지 + 드롭 집계. code_nodes = ast_reader 노드 dict(_owner 보유)."""
    by_name: dict[str, list[str]] = {}
    module_of: dict[str, str] = {}
    for fn in code_nodes:
        by_name.setdefault(_bare_name(fn["id"]), []).append(fn["id"])
        module_of[fn["id"]] = fn.get("_owner") or ""

    wrapper_pats: dict[str, re.Pattern] = {}
    for w in wrappers:
        name = w.get("wrapper")
        pat = _wrapper_arg_pattern(name, w.get("callee_from") or "first_arg_string") if name else None
        if pat is not None:
            wrapper_pats[name] = pat

    file_cache: dict = {}
    globs = list(framework_globs)
    res = CallClassifyResult()

    for cs in call_sites:
        name = (cs.get("call_text") or "").strip()
        caller = cs.get("caller_id", "")
        if not name or not caller:
            res.dropped_incomplete += 1
            continue

        callee = _resolve_internal(name, caller, by_name, module_of)
        if callee is not None:
            res.edges.append({"rel_type": "CALLS", "from_id": caller, "to_id": callee,
                              "props": {"scope": "internal"}})
            continue

        if name in wrapper_pats:
            ln = _read_line(file_cache, cs.get("file", ""), int(cs.get("line", 0) or 0))
            m = wrapper_pats[name].search(ln) if ln else None
            extracted = m.group(1).strip() if m else None
            if not extracted:
                res.wrapper_unresolved += 1
                continue
            internal_id = _resolve_internal(extracted, caller, by_name, module_of)
            if internal_id is not None:
                res.edges.append({"rel_type": "CALLS", "from_id": caller, "to_id": internal_id,
                                  "props": {"scope": "internal"}})
            else:
                # wrapper 모듈호출 external → 정답지 스킴 {module}.{name}(module=name) 형식.
                ext_id = fqn(extracted, extracted)
                res.edges.append({"rel_type": "CALLS", "from_id": caller, "to_id": ext_id,
                                  "props": {"scope": "external"}})
                res.external_ids.add(ext_id)
            continue

        if name in _stdlib_set(_lang_of(cs.get("file", ""))):
            res.dropped_stdlib += 1
        elif _should_drop_framework(name, globs):
            res.dropped_framework += 1
        else:
            res.edges.append({"rel_type": "CALLS", "from_id": caller, "to_id": name,
                              "props": {"scope": "external"}})
            res.external_ids.add(name)
    return res


def _resolve_internal(name: str, caller: str, by_name: dict, module_of: dict) -> Optional[str]:
    """call_text → 프로젝트 루틴 id. 동명 다수면 호출자와 같은 모듈 우선(C static)."""
    matches = by_name.get(name)
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    same = [m for m in matches if module_of.get(m) == module_of.get(caller)]
    return sorted(same)[0] if same else sorted(matches)[0]
