"""테이블 R/W 링킹 — ★단일 코어(FR-007). 원본 stage1_regex_grep/regex_table_linker.py 승계.

**단일 엔진 원칙**: `link()`가 유일한 코어(정규식 grep→entity→DDL 해소→op→R/W, unresolved 수집).
- `scan-verify` CLI = `link()` + 리포트(**write 없음, dry-run**).
- `link` CLI = `link()` + `GraphStore.merge_edges`(**write**).
→ "검증한 정규식 == 적용되는 정규식"을 코드 한 곳으로 보장(drift 불가 = 환각 차단). 이 모듈엔 **write 없음** — 저장은 cli.py의 link 서브커맨드만.

LLM 0. 결정론. 파일 1회 read(모든 패턴 finditer). skillkit dict 계약:
- code_nodes: ast_reader 노드 dict `{id, props:{file_path,start_line,end_line}}`.
- tables: ddl 노드 dict `{label:"TABLE", id, props:{name}}`.
- patterns: `[{id, call_regex(<op_token>+<entity>), op_mappings:[{token,op}], entity_source}]`.
- ddl_transform: `{ddl_naming_rule, fallback_prefixes}`.
- 반환 edges: `{rel_type:"READS"|"WRITES", from_id, to_id, props:{dml_type,evidence_file,evidence_line}}`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

_SAMPLE_CAP = 25


@dataclass
class MatchSample:
    entity: str
    op_token: str
    token_recognized: bool
    resolved_table: Optional[str]


@dataclass
class LinkOutcome:
    edges: list[dict] = field(default_factory=list)          # {rel_type,from_id,to_id,props}
    unresolved: list[dict] = field(default_factory=list)     # {case_id,file,line,call_text,source_id,...}
    matched_sites: int = 0
    token_recognized: int = 0
    samples: list[MatchSample] = field(default_factory=list)


def _read_lines_text(path: Path) -> str:
    for enc in ("utf-8", "cp949"):
        try:
            return path.read_text(encoding=enc, errors="ignore" if enc == "utf-8" else "strict")
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def link(
    patterns: list[dict],
    ddl_transform: dict,
    code_nodes: list[dict],
    tables: list[dict],
    source_root: Path,
    restrict_to_files: Optional[set[str]] = None,
) -> LinkOutcome:
    """★단일 코어 — 정규식 grep → R/W 엣지 + unresolved + 매치 통계. **write 없음.**

    `restrict_to_files`가 주어지면 그 파일들만 스캔(잔여 루프가 잔여 파일만 재적용).
    """
    if not patterns:
        return LinkOutcome()
    compiled = _compile_patterns(patterns)
    if not compiled:
        return LinkOutcome()

    locator = _CodeLocator(code_nodes)
    table_lookup = _build_table_lookup(tables)
    out = LinkOutcome()

    src_files = (
        [Path(f) for f in sorted(restrict_to_files)]
        if restrict_to_files is not None
        else sorted(Path(source_root).rglob("*"))
    )
    for src_file in src_files:
        if not src_file.is_file():
            continue
        text = _read_lines_text(src_file)
        if not text:
            continue
        for pat, regex, op_lookup in compiled:
            for m in regex.finditer(text):
                groups = m.groupdict()
                entity = groups.get("entity", "")
                if not entity:
                    continue
                op_token = groups.get("op_token", "")
                line = text[: m.start()].count("\n") + 1

                token_known = op_token in op_lookup
                table_id = _resolve_table(entity, table_lookup, ddl_transform)
                caller_id = locator.locate(str(src_file), line)

                out.matched_sites += 1
                if token_known:
                    out.token_recognized += 1
                if len(out.samples) < _SAMPLE_CAP:
                    out.samples.append(MatchSample(entity, op_token, token_known, table_id))

                if table_id is None or caller_id is None:
                    out.unresolved.append({
                        "case_id": f"{pat['id']}:{src_file}:{line}",
                        "file": str(src_file), "line": line, "call_text": m.group(0),
                        "source_id": caller_id or "",
                        "ddl_lookup": "not_found" if table_id is None else f"found:{table_id}",
                        "pattern_id": pat["id"],
                    })
                    continue

                std_op = op_lookup.get(op_token)
                relation = _op_to_relation(std_op) if std_op else "READS"  # 미인식=보수적 READS(verify서 탈락)
                out.edges.append({
                    "rel_type": relation, "from_id": caller_id, "to_id": table_id,
                    "props": {"dml_type": std_op or "", "evidence_file": str(src_file),
                              "evidence_line": line},
                })
    return out


def verify_report(
    call_regex: str,
    patterns_op_mappings: list[dict],
    ddl_transform: dict,
    code_nodes: list[dict],
    tables: list[dict],
    source_root: Path,
    restrict_to_files: Optional[set[str]] = None,
) -> str:
    """scan-verify(dry-run) — 후보 정규식 1개를 `link()`에 돌려 리포트. **write 없음.**

    `(?P<entity>)` 누락·문법오류를 거부(FR-006). 매치·R/W엣지·미해결·해소샘플 [O]/[X]를 리포트.
    """
    if "(?P<entity>" not in call_regex:
        return "MISSING_GROUP: 정규식에 (?P<entity>...) 명명 그룹 필수(테이블 이름 캡처)."
    try:
        re.compile(call_regex)
    except re.error as e:
        return f"INVALID_REGEX: {e}"

    candidate = {"id": "candidate", "call_regex": call_regex,
                 "op_mappings": patterns_op_mappings or [], "entity_source": "first_arg_string"}
    out = link([candidate], ddl_transform, code_nodes, tables, source_root, restrict_to_files)
    if out.matched_sites == 0:
        return ("매치 0건 — 이 정규식은 어떤 호출과도 안 맞음. "
                "wrapper 이름·따옴표·공백(\\s*)·인자 구분자 재확인.")
    shown = out.samples[:20]
    token_ratio = out.token_recognized / out.matched_sites if out.matched_sites else 0.0
    lines = [
        f"매치 {out.matched_sites}건 · R/W엣지 {len(out.edges)}건 · 미해결 {len(out.unresolved)}건 · "
        f"token인식 {token_ratio:.0%}",
        f"추출 샘플(앞 {len(shown)}건):",
    ]
    for s in shown:
        mark = "O" if s.resolved_table else "X"
        lines.append(f"  [{mark}] entity='{s.entity}' op_token='{s.op_token}' -> "
                     f"{s.resolved_table or 'DDL 테이블 아님'}")
    lines.append("힌트: [X] 다수 + entity에 '_s0024' 꼬리 → entity 그룹이 너무 넓음(경계 좁혀라). "
                 "op_token이 변수명이면 op_token 그룹 교정. [X] 일부면 그 테이블은 범위 밖(external)일 수 있음.")
    return "\n".join(lines)


# ── 헬퍼 (원본 계승) ──────────────────────────────────────────
def _op_to_relation(op: str) -> str:
    return "READS" if op == "SELECT" else "WRITES"


def _compile_patterns(patterns: list[dict]):
    compiled = []
    for pat in patterns:
        try:
            regex = re.compile(pat["call_regex"])
        except re.error:
            continue  # 컴파일 실패 패턴 건너뜀(cli가 집계 표면화 — FR-015)
        op_lookup = {m["token"]: m["op"] for m in (pat.get("op_mappings") or [])}
        compiled.append((pat, regex, op_lookup))
    return compiled


class _CodeLocator:
    """file_path + line → code id (노드 범위 매칭)."""

    def __init__(self, code_nodes: list[dict]):
        self.by_file: dict[str, list[tuple[int, int, str]]] = {}
        for n in code_nodes:
            p = n.get("props") or {}
            fp = p.get("file_path") or ""
            if not fp:
                continue
            self.by_file.setdefault(fp, []).append(
                (int(p.get("start_line") or 0), int(p.get("end_line") or 0), n["id"]))
        for k in self.by_file:
            self.by_file[k].sort()

    def locate(self, file_path: str, line: int) -> Optional[str]:
        cands = self.by_file.get(file_path)
        if cands is None:
            for k, v in self.by_file.items():
                if file_path.endswith(k) or k.endswith(file_path):
                    cands = v
                    break
        if not cands:
            return None
        for start, end, fid in cands:
            if start <= line <= end:
                return fid
        return None


def _build_table_lookup(tables: list[dict]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for t in tables:
        tid = t["id"]
        name = (t.get("props") or {}).get("name") or tid.rsplit(".", 1)[-1]
        for key in (name, name.upper(), name.lower()):
            lookup.setdefault(key, tid)
    return lookup


def _resolve_table(entity: str, lookup: dict[str, str], transform: dict) -> Optional[str]:
    rule = (transform or {}).get("ddl_naming_rule", "as_is")
    candidates = [entity, entity.upper(), entity.lower()]
    if rule == "camel_to_snake_upper":
        candidates.append(_camel_to_snake(entity).upper())
    elif rule == "snake_to_camel":
        candidates.append(_snake_to_camel(entity))
    for prefix in (transform or {}).get("fallback_prefixes") or []:
        candidates.extend([f"{prefix}{entity}", f"{prefix}{entity.upper()}"])
    for c in candidates:
        if c in lookup:
            return lookup[c]
    return None


def _camel_to_snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _snake_to_camel(name: str) -> str:
    parts = name.lower().split("_")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])
