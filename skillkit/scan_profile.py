"""ScanProfile — scan 산출의 durable 저장·검증 가드·프리픽스 승격 텍스트.

프로파일 계약(spec Key Entities): matched_skill·confidence·evidence·evidence_locations +
framework_runtime_functions(glob) + call_wrappers[{wrapper,callee_from}] +
table_access_patterns[{id,call_regex,op_mappings,entity_source}] + ddl_transform +
codebase_notes(op 신호 포함) + glossary_seed + no_match_reason.

★T001 결과 = (a): 승격 = 프로파일 텍스트를 references 파일로 써두고 **노드 루프 진입 전 1회 로드**.
루프 중 재로드·수정 금지(재로드=서픽스 트랩, 수정=캐시 미스). `promotion_text()`가 그 고정 블록을 만든다.
"""
from __future__ import annotations

import json
from pathlib import Path

_FIELDS = ("matched_skill", "confidence", "evidence", "evidence_locations",
           "framework_runtime_functions", "call_wrappers", "table_access_patterns",
           "ddl_transform", "codebase_notes", "glossary_seed", "no_match_reason")


def empty_profile() -> dict:
    return {"matched_skill": None, "confidence": 0.0, "evidence": "", "evidence_locations": [],
            "framework_runtime_functions": [], "call_wrappers": [], "table_access_patterns": [],
            "ddl_transform": {"ddl_naming_rule": "as_is", "fallback_prefixes": []},
            "codebase_notes": "", "glossary_seed": [], "no_match_reason": None}


def load(path: Path) -> dict:
    prof = empty_profile()
    if Path(path).is_file():
        prof.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return prof


def save(path: Path, profile: dict) -> None:
    Path(path).write_text(json.dumps({k: profile.get(k) for k in _FIELDS},
                                     ensure_ascii=False, indent=2), encoding="utf-8")


def validate(profile: dict, code_node_bare_names: set[str]) -> list[str]:
    """검증 가드 — 조용한 실패 방지. 경고 문자열 리스트 반환(빈 리스트=정상)."""
    warns: list[str] = []
    # FR-005: 프로젝트 자기 함수를 framework 목록에 넣으면 그 호출이 그래프에서 소멸.
    for fnc in profile.get("framework_runtime_functions") or []:
        if "*" not in fnc and fnc in code_node_bare_names:
            warns.append(f"framework_runtime_functions에 프로젝트 자기함수 '{fnc}' 혼입 "
                         "→ 그 함수 호출이 그래프에서 사라짐(제거 요망).")
    # codebase_notes에 op 결정 신호 있는지(FR-013) — 테이블 패턴이 있는데 notes 비면 경고.
    if profile.get("table_access_patterns") and not (profile.get("codebase_notes") or "").strip():
        warns.append("table_access_patterns가 있는데 codebase_notes(op 결정 신호)가 비었음(FR-013).")
    return warns


def promotion_text(profile: dict) -> str:
    """★승격용 고정 프리픽스 블록(T001=(a): references 파일에 써서 노드 루프 전 1회 로드).

    가변값(타임스탬프·실행ID) 절대 금지 — byte-stable(FR-014). 프로파일 내용만.
    """
    lines = ["# scan 프로파일 (프리픽스 승격 — 노드 루프 전 1회 로드, 루프 중 불변)", ""]
    if profile.get("codebase_notes"):
        lines += ["## codebase_notes", profile["codebase_notes"].strip(), ""]
    frw = profile.get("framework_runtime_functions") or []
    if frw:
        lines += ["## framework_runtime_functions (호출그래프 드롭)", ", ".join(frw), ""]
    wrp = profile.get("call_wrappers") or []
    if wrp:
        lines += ["## call_wrappers"]
        lines += [f"- {w.get('wrapper')} (callee_from={w.get('callee_from')})" for w in wrp]
        lines += [""]
    pats = profile.get("table_access_patterns") or []
    if pats:
        lines += ["## table_access_patterns"]
        for p in pats:
            oms = ", ".join(f"{m['token']}={m['op']}" for m in (p.get("op_mappings") or []))
            lines += [f"- {p.get('id')}: `{p.get('call_regex')}` ({oms})"]
        lines += [""]
    gseed = profile.get("glossary_seed") or []
    if gseed:
        lines += ["## glossary_seed (씨앗, 불변)"]
        lines += [f"- {g}" for g in gseed]
        lines += [""]
    return "\n".join(lines).rstrip() + "\n"
