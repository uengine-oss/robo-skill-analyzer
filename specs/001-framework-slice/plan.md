# Implementation Plan: Framework 분석 첫 슬라이스 (순수 skill)

**Branch**: `001-framework-slice` | **Date**: 2026-07-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-framework-slice/spec.md`

## Summary

Framework 소스를 **Claude Code skill이 오케스트레이션**하고, **결정론 그래프 MCP 서버(파이썬)**가 구조·저장·스트리밍을 받치며, **Claude 서브에이전트**가 의미를 채워 현행 Neo4j 스키마에 유효한 설계 그래프 + NDJSON을 만든다. 첫 슬라이스는 파싱을 새로 짜지 않고 **기존 ANTLR 산출(`data/analysis/zapamcom/*.json`)을 재사용**해 그래프 MCP + 스킬 + 의미분석의 새 구조를 검증한다.

## Technical Context

**Language/Version**: Python 3.11+ (그래프 MCP 서버). 파서는 기존 자바 ANTLR 산출 재사용(이번 슬라이스는 파서 코드 미작성).

**Primary Dependencies**: `mcp`(FastMCP, robo-architect와 동일 패턴) · `neo4j`(파이썬 드라이버) · 결정론 링킹/후처리는 현행 analyzer 알고리즘 승계 · 의미분석 = Claude 서브에이전트(Claude Code Task).

**Storage**: Neo4j (첫 실행은 **throwaway DB**, 헌법 X). 노드 라벨=antlr TYPE UPPER_SNAKE·단일 `id`·빈값 미저장.

**Testing**: 실코퍼스 검증(`data/source/zapamcom`) + 원문 대조(구조 정확도) + 스키마 유효성 쿼리 + NDJSON 형식 대조. 단위테스트=pytest(로더/링커/props 헬퍼).

**Target Platform**: 사용자 로컬 Claude Code + 로컬 Neo4j. MCP 서버는 `.mcp.json`으로 로컬 stdio 기동(codegraph처럼).

**Project Type**: Claude Code **skill + MCP 도구 서버**(배포 서비스 아님).

**Performance Goals**: zapamcom(파일 2개) 완주. 대량 성능은 후속(warm JVM 파서·병렬).

**Constraints**: 큰 JSON은 컨텍스트에 안 올림(매니페스트만) · 메인=커서만 · 상세=Neo4j · 서브=요약만.

**Scale/Scope**: 첫 슬라이스 = 파일 2개(zapamcom). 후속 = Java 대상(library_system/loan-ejb)·DBMS·warm JVM 파서.

## Constitution Check

*GATE: Phase 0 전 통과, Phase 1 후 재확인.*

| 원칙 | 상태 | 근거 |
|---|---|---|
| I 순수skill(Claude=뇌) | ✅ PASS | 스킬이 오케스트레이션, 의미=Claude 서브에이전트, Qwen 미사용 |
| II 파서=MCP 서버 | ⏸ DEFERRED | 첫 슬라이스는 기존 AST 재사용(spec Out of Scope). 파서 MCP·warm JVM은 후속 슬라이스. **위반 아님**(범위 밖 명시) |
| III parse=전체 배치 | ✅ PASS(승계) | 기존 AST는 이미 대상 전체 배치 산출. 낱개 호출 없음 |
| IV 구조=도구/의미=Claude | ✅ PASS | 링킹=결정론 그래프 MCP, 의미=Claude |
| V 링킹 발견 스위치 | ✅ PASS | Framework 발견 ON. **APPLY_TOOL_SHAPE 결정(아래)** |
| VI 컨텍스트 안 터짐 | ✅ PASS | 메인 커서만·서브 격리·상세 Neo4j |
| VII 스킬 2개·공통 MCP | ✅ PASS | 이번엔 framework 스킬만. 공통 로직=그래프 MCP(복붙 0) |
| VIII 출력계약 보존 | ✅ PASS | Neo4j 스키마·NDJSON 현행 유지 |
| IX SDD | ✅ PASS | specify→plan→tasks→implement |
| X 실행 안전 | ✅ PASS | throwaway DB + 동의, 현행 5502 미기동 |

**결정 — TODO(APPLY_TOOL_SHAPE) 해소**: 적용 툴은 **2개**로 둔다 — ① `link_structure`(AST 기반: CALL·PARENT_OF·NEXT·HAS_MEMBER 등 구조 엣지, DBMS/Framework 공통) ② `apply_table_patterns(patterns)`(정규식 기반: Framework 발견 패턴을 소스에 적용해 READS/WRITES). 근거: 적용 메커니즘이 실제로 다름(AST 걷기 vs 정규식 grep) — 헌법 V의 "정직한 단서" 그대로. generic 1개 강제 통합은 인위적.

**결정 — TODO(SKILL_HOME) 부분 해소**: 첫 슬라이스는 **이 레포(robo-skill-analyzer) 단일 폴더**에 스킬 + 그래프 MCP를 함께 둔다. 파서 MCP 분리(robo-code-parser)는 파서 슬라이스에서 재검토.

## Project Structure

### Documentation (this feature)

```text
specs/001-framework-slice/
├── plan.md              # 이 파일
├── research.md          # Phase 0 (재사용 근거·현행 알고리즘 매핑)
├── data-model.md        # Phase 1 (노드/엣지 스키마 — 현행 계약 승계)
├── contracts/           # Phase 1 (MCP 툴 시그니처·NDJSON 이벤트)
├── quickstart.md        # Phase 1 (실행·검증 절차)
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
robo-skill-analyzer/
├── .claude/skills/
│   └── analyze-framework/
│       └── SKILL.md              # Framework 오케스트레이터(Claude 뇌): parse재사용→skeleton→발견/적용→서브 의미→커서
├── mcp/
│   ├── graph_server.py           # FastMCP 서버: 아래 툴 등록
│   ├── neo4j_io.py               # 드라이버·ensure_schema·MERGE·props_nonempty·wipe(throwaway)
│   ├── ast_loader.py             # AST JSON → 노드/엣지 (framework: role_of, CodeNode/Module, call_sites)
│   ├── linking.py                # link_structure(CALL by name) + apply_table_patterns(regex R/W) + residual 표식
│   ├── postprocess.py            # 군집(연결성)·health (LLM 0)
│   └── ndjson.py                 # 이벤트 emit(node/relationship/phase/stream_end)
├── prompts/framework/
│   ├── code_summary.md           # 요약+stereotype+logical_name (현행 yaml 이식)
│   ├── code_table_insights.md    # 테이블 역할·컬럼 의미
│   └── code_rules_examples.md    # 규칙+예시(given/when/then)+질문, 환각 금지
├── .mcp.json                     # graph MCP 등록(로컬 stdio)
└── specs/001-framework-slice/
```

**Structure Decision**: 단일 폴더(robo-skill-analyzer). `mcp/`=결정론 도구(파이썬 FastMCP), `.claude/skills/`=Claude 뇌, `prompts/`=서브에이전트 지침. 공통 로직은 전부 `mcp/`에 있어 스킬 간 복붙 0(헌법 VII).

## Design Notes (Phase 0/1 요지)

**재사용 매핑(현행 analyzer → 그래프 MCP 툴)**:
- `load_skeleton(target)` ← 현행 step2 `load_ast`(framework: `role_of`·CodeNode/Module/call_sites). AST JSON 읽어 Neo4j 뼈대(의미 null) + 매니페스트 반환.
- `link_structure()` ← 현행 step4 `link_calls_by_name`(call_sites 결정론 분류: internal 우선·wrapper·stdlib/framework 드롭·external).
- `apply_table_patterns(patterns)` ← 현행 step4 `RegexTableLinker`(scan 정규식으로 R/W). 발견은 스킬(에이전트)이 산출.
- `graph_read_context(node_ids)` ← 현행 step5 `build_context`(reads/writes/callees/callers/referenced).
- `graph_write_semantics(node_id, result)` ← 현행 step6 영속화(update_summaries + example mapping) + 스키마 검증.
- `graph_stream_ndjson(event)` ← 현행 `NDJSONStream`/`graph_stream`(이벤트 형식 동일).
- `post_process()` ← 현행 step7 build_components(연결성)·health (LLM 0).

**MCP 툴 계약(초안, contracts/에 상세)**:
| 툴 | 시그니처 | 역할 |
|---|---|---|
| load_skeleton | (target_path) → manifest{nodes,edges,work_queue} | AST→Neo4j 뼈대(의미 null), 매니페스트만 |
| link_structure | () → {calls_added} | CALL 등 구조 엣지 결정론 적재 |
| apply_table_patterns | (patterns) → {rw_added, residual_cases} | 발견 정규식 적용→R/W, 잔여 반환 |
| graph_read_context | (node_ids) → context | 노드별 분석 컨텍스트 조립 |
| graph_write_semantics | (node_id, result) → ok | 의미 저장(스키마 검증) |
| graph_stream_ndjson | (event) → ok | NDJSON 방출 |
| post_process | () → {components, health} | 군집·건강도(결정론) |
| profile_store/read | (project, profile) | 전역 프로파일 durable |

**의미분석 3분할(현행 스키마 유지)**: `code_summary`(summary·stereotype·logical_name) / `code_table_insights`(reads/writes 있을 때) / `code_rules_examples`(rules[statement,coupled_domains,examples[given/when/then/affected_tables]] + questions). 환각 금지: 근거 없으면 규칙 대신 질문.

**NDJSON 이벤트(현행 계약)**: `phase_event`·`node_event{op:merge,label,id,props}`·`relationship_event{op:merge,rel_type,from,to,props}`·`stream_end`.

## Complexity Tracking

> 헌법 위반 없음(II는 범위 밖 DEFERRED, 위반 아님). Complexity Tracking 해당 없음.
