# Implementation Plan: scan 2모드 + 결정론 링킹

**Branch**: `003-scan-two-modes-linking` | **Date**: 2026-07-03 | **Spec**: [spec.md](spec.md)

**Input**: `specs/003-scan-two-modes-linking/spec.md` (FR-001~021, SC-001~007)

## Summary

002 캐싱 뼈대 위에 ③scan(발견)+④링킹(적용)을 얹어 정답지의 CALLS·READS·WRITES를 재현한다. **발견 = Claude 메인 루프(1회, 2모드, 자기보정)**, **적용·verify·DDL적재 = skillkit Bash CLI(결정론, LLM 0)**. 링킹 코어는 원문(`RegexTableLinker`)을 그대로 계승 — **verify와 apply가 같은 코어를 호출**(FR-007)하되 verify는 write 안 함(dry-run 리포트), apply는 write. 이식 원본: `step3_scan_project/`·`shared/lang/call_classifier.py`·`step4_linking/stage1_regex_grep/regex_table_linker.py`·`stage3_residual_patterns/residual_pattern_loop.py`·`shared/ddl/parser.py`·`data_models/agent_output.py`(ScanResult).

## Technical Context

**Language/Version**: Python 3.12 (venv `.venv/Scripts/python.exe`) — 002 skillkit 계승.
**Primary Dependencies**: neo4j 6.2.0(기존) + **sqlglot 신규**(DDL 파싱, FR-010). LLM 라이브러리 없음(purity).
**Storage**: Neo4j throwaway DB `skill`(쓰기) · DB `neo4j`(정답지, 읽기전용). scan 프로파일 = durable 파일.
**Testing**: 실측 대조 — `tools/compare_ground_truth.py`(양방향 차집합, `--edge` 확장) + 캐싱 세션 JSONL(`cli.py usage`) + purity grep.
**Target Platform**: 로컬 Claude Code 메인 루프 + Windows Git-Bash. stdout utf-8 reconfigure, 경로 D:/·C:/.
**Project Type**: 순수 skill(메인 루프 오케스트레이터) + Bash 번들 CLI(skillkit).
**Performance Goals**: 링킹은 파일 1회 read(N+M*P) 결정론 0토큰. scan은 1회. 노드 루프 캐싱 002 보전(cache_read>0).
**Constraints**: byte-stable 프리픽스(프로파일 승격 후에도), throwaway 가드, Sonnet 고정, 출력 스키마·NDJSON 1:1.
**Scale/Scope**: 검증 대상 = zapamcom(Framework, 2파일 38함수). scan 2모드 + call 링킹 + 테이블 R/W + 잔여 + DDL 적재 + 프로파일 승격.

## Constitution Check

*GATE: Phase 0 전 통과 필수. Phase 1 설계 후 재점검.* 헌법 v2.0.0 대비:

| 원칙 | 003 적용 | 판정 |
|---|---|---|
| **I. 순수 skill 메인루프** | scan 발견 = 메인 루프 1회(서브에이전트·direct-API·MCP 없음). ★레거시 잔여루프는 `run_structured_agent`(서브에이전트)를 썼으나 **순수 skill에선 잔여 패턴 발견도 메인 루프**가 한다(verify·apply만 CLI). | ✅ PASS |
| **II. 결정론 = Bash CLI(MCP 아님)** | ddl·scan-verify·link 전부 `python skillkit/cli.py`. MCP 0. | ✅ PASS |
| **IV. 구조=도구, 의미=Claude** | call 분류·테이블 R/W·DDL = 결정론 코드. scan은 정규식/패턴 **제안**만, 판정은 verify 실측. 근거 없으면 지어내지 않음(no_match_reason·미해결 로그). | ✅ PASS |
| **V. 링킹 발견→적용(결정론)→잔여 + scan 2모드** | 이 spec의 본체. **TODO(APPLY_TOOL_SHAPE) 해소 필요**(아래 Structure Decision). | ✅ PASS(결정 반영) |
| **VI. byte-stable 프리픽스 + 커서만** | 프로파일 승격 후에도 프리픽스 byte-stable(FR-014), 실행 내내 고정. ★003 glossary는 **씨앗 1회 승격**(라운드 성장·라운드경계 재캐시는 ⑥ — 003은 그 계단 안 만듦 = VI의 부분집합). | ✅ PASS |
| **VIII. 출력 전속성** | CALLS·READS·WRITES·external stub·HAS_COLUMN·FK·BELONGS_TO(DDL) 현행 스키마·NDJSON 1:1(FR-015·FR-018). | ✅ PASS |
| **IX. SDD** | specify→(리뷰)→plan(지금)→tasks→implement→analyze. | ✅ PASS |
| **X. 실행 안전** | throwaway `skill`만 쓰기, 정답지 `neo4j` 읽기전용(FR-020). "됐다"는 실측 후. | ✅ PASS |
| **Additional: Sonnet 고정·effort·1콜** | 모델 고정, scan은 발견이라 1콜 구조화출력은 ⑥ 것(003 무관). | ✅ PASS |

**위반 0** → Complexity Tracking 비움. ★Constitution 핵심 확인: **purity 경계** — scan/잔여의 "제안"은 Claude 메인 루프(토큰 씀), **verify 실행·apply·ddl은 skillkit(LLM 0)**. 이 경계가 흐려지면 안 됨(SC-005 grep으로 재증명).

## Project Structure

### Documentation (this feature)

```text
specs/003-scan-two-modes-linking/
├── plan.md              # 이 파일
├── research.md          # Phase 0 — 이식 원본 매핑·sqlglot 결정·잔여 상태머신
├── data-model.md        # Phase 1 — ScanProfile/TableAccessPattern/LinkOutcome/DDL 노드
├── contracts/           # Phase 1 — cli-subcommands.md(ddl/scan-verify/link I/O) · scan-profile.schema.json
├── quickstart.md        # Phase 1 — zapamcom 실행·대조 레시피
└── tasks.md             # Phase 2 (speckit-tasks, plan 아님)
```

### Source Code (skillkit 확장 — 002 위에 add)

```text
project/robo-skill-analyzer/
├── skillkit/                        # 기존(002) + 신규(003)
│   ├── ddl.py                 (신규) # sqlglot DDL 파싱 → TABLE/COLUMN/SCHEMA/HAS_COLUMN/FK/BELONGS_TO
│   ├── regex_link.py          (신규) # ★단일 링킹 코어: link(patterns,ddl_transform,nodes,tables,root)→LinkOutcome
│   │                                 #    verify_report(dry-run, write X) + apply(write O) 둘 다 이 코어 호출
│   ├── call_classify.py       (신규) # 5순위 결정론 → CALLS 엣지 (internal/wrapper/stdlib/framework/external)
│   ├── scan_profile.py        (신규) # ScanProfile load/save(durable)·검증 가드·프리픽스 승격 텍스트 생성
│   ├── stdlib/                (신규) # c/java/python_stdlib.json (이식)
│   ├── ids.py props.py ndjson.py ontology.py ast_reader.py    # 기존(002)
│   ├── reference_linker.py neo4j_store.py skeleton.py         # 기존(002)
│   └── cli.py                 (수정) # 서브커맨드 추가: ddl · scan-verify · link
├── .claude/skills/analyze-framework/
│   ├── SKILL.md               (수정) # scan 2모드 오케스트레이션 + 자기보정 루프 + 프로파일 승격 지시(byte-stable)
│   └── references/            (수정) # scan 프롬프트(범용·다중 프레임워크), 정규식·wrapper 예시
├── tools/compare_ground_truth.py    (수정) # --edge CALLS/READS/WRITES 양방향 + 차이의 프로파일 근거 출력
└── data/ddl/zapamcom_schema.sql     # 입력(DDL, 기존)
```

**Structure Decision — TODO(APPLY_TOOL_SHAPE) 해소**: 적용 CLI는 **generic 1개(`link`)** 로 둔다(구조/정규식 2개로 안 쪼갬). 이유: call 분류(CALLS)와 테이블 R/W(READS/WRITES)는 **입력(scan 프로파일)·출력(엣지+NDJSON)·소비 DB가 동일**해 한 번의 "프로파일 적용"으로 원자화하는 게 자연스럽다. verify는 별도(`scan-verify`, 자기보정 루프용 dry-run). DDL은 전제 로더(`ddl`). → 서브커맨드 3개: `ddl` · `scan-verify` · `link`. **단일 엔진(regex_link.py)은 명령이 아니라 모듈**로, `scan-verify`와 `link`가 공유(아래 결정 #1).

## Key Design Decisions (spec 리뷰 5개 조임의 구조 실현)

### #1 ★ verify 엔진 == 링킹 엔진 (단일 코어) — FR-007

`skillkit/regex_link.py`에 **단일 코어** `link(patterns, ddl_transform, code_nodes, tables, source_root, restrict_to_files) -> LinkOutcome`(원문 `RegexTableLinker.link` 계승: 파일 1회 read→finditer→entity→`_resolve_table`→op→R/W, unresolved 수집). 이 코어를 **두 소비자가 공유**:
- `scan-verify <call_regex>` = 코어 1회 실행 → 리포트(매치·R/W엣지·미해결·해소샘플 [O]/[X])만 stdout. **Neo4j write 없음(dry-run).** 원문 `verify_table_patterns`가 `RegexTableLinker().link()`를 그대로 호출하는 구조 그대로.
- `link` = 코어 실행 → 결과 엣지를 **Neo4j write + NDJSON emit**. 차이는 오직 "write 하나".

→ "검증한 정규식 == 적용되는 정규식"이 코드 한 곳으로 보장(drift 불가 = 환각 차단). call 분류도 동일 철학: `call_classify.py` 코어를 `link`이 호출(별도 verify 불필요 — 결정론 매칭이라 실측 대조가 곧 검증).

### #2 잔여 루프 상태머신 — FR-008·FR-009 (발산 방지)

메인 루프가 오케스트레이션(원문 `run_residual_loop`의 상태전이 계승, 단 `_find_pattern`의 서브에이전트 → **메인 루프**):
```
baseline = link(scan.patterns, restrict=잔여파일)           # 결정론 단계가 이미 만든 엣지 기준선
for round in 1..MAX(=ENV residual_max_rounds):
  후보패턴 ← 메인 루프가 잔여 샘플(~30) 보고 공통 패턴 제안
  verdict ← scan-verify(후보, restrict=잔여파일)            # 통과 못하면 → 종료
  applied ← link(scan.patterns + 누적후보, restrict=잔여파일)
  진전 ← case_id 집합 diff(resolved = prev−next, new = next−prev)   # 카운트 아닌 집합 변화
  if 개선 없음(resolved==0 and new==0) → 종료               # no-improvement
종료조건: 잔여 0 / 패턴 못찾음 / verify 실패 / 진전 0 / MAX 도달
끝내 못 푼 잔여 = 정직하게 "미해결" 반환(가짜 답 X)
```
- **no-improvement 측정 = 해소 case_id 집합 변화 0**(원문 그대로 — 카운트 비교는 해소·신규 동률 오판). MAX 라운드 캡 = ENV 값(기본 3, plan tasks에서 확정). 진전·종료 사유 표면화(FR-015 조용한 실패 금지).

### #3 DDL 로더 ↔ 002 스키마 비충돌 — FR-010·FR-019

`ddl.py` = `parse_ddl_file`(sqlglot) 이식 → `TABLE`/`COLUMN`/`SCHEMA` + `HAS_COLUMN`·`FK`·`BELONGS_TO`(Table→Schema). **id 충돌 없음 검증**:
- TABLE id = `fqn(db, schema, name)` — zapamcom은 db/schema 빈값 → id = 테이블명(예 `zpay_ap_rltm_auth_hst`). 002 FUNCTION id = `zapamcom.zapamcom10060.func`(점 3단계). **라벨(TABLE vs FUNCTION)·id 스킴 모두 불일치 = 별개 노드**(충돌 0). 정답지 TABLE id도 동일(실측: `zpay_ap_rltm_auth_hst`, 컬럼 31개) → 대조 정합.
- 의존: **sqlglot venv 추가**(tasks에서 `pip install sqlglot`). Oracle 정규화(VARCHAR2·TABLESPACE·`/`)·COMMENT ON 정규식 포함.

### #4 프로파일 승격 타이밍 (캐시 안 깸) — FR-013·FR-014·SC-004

승격은 **정확히 1회, scan 종료 후 노드 루프 시작 전**:
```
scan(2모드, 자기보정) 완료 → scan_profile.py가 프로파일 durable 저장·검증
   → 프리픽스 승격(프로파일 텍스트를 SKILL 프리픽스 뒤 고정 블록으로, 1회)
   → 노드 루프(프로파일 고정 = byte-stable, 노드당 cache_read>0)
```
- 프리픽스 = [SKILL.md 금괴(불변)] + [scan 프로파일(이 실행 고정)] + [노드별 휘발 서픽스]. 노드 루프 **중간에 프로파일 수정 금지**(수정하면 그 지점부터 캐시 미스). codebase_notes는 op 결정 신호 1줄 포함(FR-013).
- ★실측 게이트: 승격 후 노드당 cache_read>0(002 관측경로) — scan의 verify 다수 호출이 후속 노드 루프 캐싱을 안 깨는지 확인(SC-004). *승격의 정확한 Claude-Code 주입 방식은 tasks에서 002-style 미니 실측으로 확정(가변값 0 검증).*

### #5 대조 스크립트 --edge 확장 — SC-001·SC-002 (FR-012 강제)

`compare_ground_truth.py`가 이미 `--edge` 옵션 보유(002에서 작성). 003에서:
- CALLS(**내부+외부**)·READS·WRITES를 (from,to) 쌍 **양방향 차집합**(교집합/누락/과잉) 출력.
- ★**각 차이의 프로파일 근거 출력**: 누락/과잉 건마다 "어느 framework glob·어느 wrapper·어느 stdlib 엔트리·어느 미해결 case가 근거인지" 표기 → FR-012(판정 선고정)를 스크립트가 강제(근거 없는 차이 = 결함). 외부 CALLS는 wrapper→callee 해소가 정답지 외부호출과 일치하는지(SC-001).

## Phase 0 — research.md (요지)

- 이식 원본 file:line 매핑(위 Summary) + 각 원문의 순수skill 적응(서브에이전트→메인루프, submit_scan→네이티브 구조화출력, ENV 상수→plan 값).
- sqlglot 채택 근거(다방언·Oracle·COMMENT ON) vs 대안(정규식 자작 = Oracle 물리옵션에 취약). 폐기: Joern·tree-sitter.
- ProFrame zapamcom 패턴 실측: wrapper `mpfm_dlcall`(first_arg_string), framework `PFM_*`/`mpfm_*`/`PRINT_*`, 테이블 `mpfmdbio("<entity>_<op><NNNN>")` op=i/s/u/d. entity 경계(op 꼬리 제외)가 자기보정 루프의 핵심 조정점.

## Phase 1 — data-model / contracts / quickstart (요지)

- **data-model.md**: ScanProfile(FR 계약)·TableAccessPattern·OpMapping·CallWrapper·DdlTransform·GlossarySeed·LinkOutcome(edges/unresolved/samples)·DDL 노드(Table/Column/Schema). 원문 `agent_output.py`·`graph_nodes.py` 계승.
- **contracts/cli-subcommands.md**: `ddl --ddl-dir --db` / `scan-verify <call_regex>` / `link --profile <json> [--residual-round]` 의 stdin/stdout/exit 계약. **scan-profile.schema.json**(구조화출력 스키마).
- **quickstart.md**: `ddl` 적재 → scan(2모드 메인루프) → `link` → `compare_ground_truth.py --edge CALLS --edge READS --edge WRITES` → 캐싱 `usage`.

## Complexity Tracking

*위반 0 — 비움.*
