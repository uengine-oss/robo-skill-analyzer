# Tasks: Framework 분석 첫 슬라이스 (순수 skill)

**Feature**: `001-framework-slice` | **Plan**: [plan.md](./plan.md) | **Spec**: [spec.md](./spec.md)

규칙: `[P]`=병렬 가능(독립 파일). 의존은 순서로 표기. 각 태스크는 FR/US 매핑. 실행(Phase 4)은 헌법 X(throwaway DB + 동의) 준수.

## Phase 1 — Setup

- **T001** 프로젝트 스캐폴딩: `mcp/`·`prompts/framework/`·`.claude/skills/analyze-framework/`·`.mcp.json` 생성, 파이썬 venv + deps(`mcp`, `neo4j`). (인프라)
- **T002** [P] 테스트 대상 확인: `data/source/zapamcom` 존재 + `data/analysis/zapamcom/*.json` AST 존재 확인, sample 포인터 기록. (US1)

## Phase 2 — 그래프 MCP: 결정론 도구 (구조=도구, 헌법 IV)

현행 analyzer의 검증된 알고리즘 승계(plan Design Notes 매핑). 각 모듈은 독립 파일 → 상당수 [P].

- **T003** [P] `mcp/neo4j_io.py`: 드라이버·`ensure_schema`(제약)·`props_nonempty`(빈값 미저장)·`merge_nodes`/`merge_edges`(UNWIND 배치)·`wipe_throwaway`(가드: DB명이 throwaway일 때만). (FR-005, FR-009)
- **T004** `mcp/ast_loader.py` + `load_skeleton(target)` 툴: framework AST JSON → 노드(role_of·CodeNode/Module)·엣지(PARENT_OF/HAS_MEMBER/BELONGS_TO)·call_sites 수집 → Neo4j 뼈대(의미 null) + **매니페스트{nodes,edges,work_queue}만** 반환. (FR-001, FR-002, FR-005) — 현행 step2 승계, T003 의존.
- **T005** `mcp/linking.py`: `link_structure()`(call_sites→CALLS 결정론 분류: internal 우선·wrapper·stdlib/framework 드롭·external) + `apply_table_patterns(patterns)`(정규식 R/W 적용, 재실행 동일=결정론) + residual 표식. (FR-003, US3, SC-006) — 현행 step4 승계, T004 의존.
- **T006** [P] `mcp/ndjson.py`: `graph_stream_ndjson(event)` — `phase_event`·`node_event{op,label,id,props}`·`relationship_event{op,rel_type,from,to,props}`·`stream_end`. 현행 프론트 계약과 형식 일치. (FR-006, US2, SC-005)
- **T007** [P] `mcp/postprocess.py` + `post_process()` 툴: 연결성 군집 + health(위험도) — **LLM 0**. (FR-008)
- **T008** `graph_read_context(node_ids)` + `graph_write_semantics(node_id,result)`(스키마 검증) + `profile_store/read`. 현행 step5/step6 영속화 승계. (FR-004, FR-007) — T003 의존.
- **T009** `mcp/graph_server.py`: FastMCP 서버로 T004~T008 툴 등록(robo-architect `mcp_server.py` 패턴) + `.mcp.json` 로컬 stdio 등록. (인프라) — T004~T008 의존.

## Phase 3 — Framework 스킬 + 프롬프트 (의미=Claude, 헌법 I)

- **T010** [P] `prompts/framework/{code_summary,code_table_insights,code_rules_examples}.md`: 현행 3분할 yaml 이식(summary+stereotype+logical_name / table role+컬럼 / rules[statement,coupled_domains,examples given/when/then]+questions). **환각 금지**: 근거 없으면 규칙 대신 질문. (FR-004, SC-003, SC-007)
- **T011** `.claude/skills/analyze-framework/SKILL.md`: 오케스트레이터 — ①load_skeleton→매니페스트 ②프로파일링/발견(정규식 산출) ③link_structure+apply_table_patterns ④work_queue 순회, 배치를 서브에이전트에 위임(graph_read_context→3분할 의미분석(T010)→graph_write_semantics+graph_stream_ndjson→요약만 반환) ⑤커서를 그래프에 기록 ⑥post_process. **메인=커서만, 서브=요약만.** (US1, FR-007, VI) — T009·T010 의존.

## Phase 4 — 실행 검증 (throwaway DB, 헌법 X)

- **T012** Throwaway Neo4j DB 준비 + **명시적 동의 게이트**(현행 실데이터 DB 건드리지 않음). (FR-009)
- **T013** `analyze-framework` 스킬을 `data/source/zapamcom`에 발동 → 뼈대 적재 + 의미 채움 + NDJSON. 한 번 실행 완주·부분 실패 격리. (US1, US2, SC-001)
- **T014** 검증(원문 대조): ① 스키마 유효(라벨 단일 TYPE·`id`·빈값0=SC-002) ② 구조 원문 일치(CALL/R/W 환각0=SC-004) ③ 의미 필드 채움(summary 0건 없음=SC-003) ④ NDJSON 형식 일치(SC-005) ⑤ apply 재실행 동일(SC-006) ⑥ 의미 품질 표본(현행 동등=SC-007).

## 의존 그래프 (요약)

```
T001 → T002
T001 → T003 → {T004 → T005, T008}
T003 → T006[P], T007[P]
{T004,T005,T006,T007,T008} → T009
T010[P]
{T009, T010} → T011 → T012 → T013 → T014
```

## 병렬 실행 힌트
- Phase 2 시작 후 T006·T007·T010은 서로 독립 → 병렬.
- T004→T005는 순차(로더가 call_sites/노드 선행).
