# Tasks: 캐싱 구조 + 오케스트레이션 뼈대 (순수 skill 메인 루프)

**Feature**: `002-caching-orchestration-skeleton` | **Input**: spec.md·plan.md·research.md·data-model.md·contracts/·quickstart.md

**대상**: zapamcom(C, Framework). AST = `data/analysis/zapamcom/*.json` 재사용. throwaway DB `skill`만. **⛔ 폐기 프로토타입 `graphmcp/`에 덧대지 말 것 — `skillkit/` 신규 작성.** CALLS 위상정렬은 범위 밖(라운드=임의배치).

**경로 규약**: 레포 루트 = `project/robo-skill-analyzer/`. CLI = `skillkit/`, 스킬 = `.claude/skills/analyze-framework/`.

---

## Phase 1: Setup & Observation Spike ★BLOCKING (뼈대보다 먼저)

> **이 Phase가 통과해야 이후 진행.** 완료판정(SC-002)이 관측에 걸려 있으므로 관측 경로를 먼저 실측 확정한다.

- [x] T001 ★관측 경로 spike — `specs/002-caching-orchestration-skeleton/spike-observability.md`에 확정 기록. (FR-010·SC-002 전제) ✅ 세션 JSONL로 per-node cache_read 실측(318/318 cache_read>0), 강등 불필요.
  - Windows에서 **Bash 번들 CLI 호출 방식 확정**(WSL / Git-Bash / `python` 직접 중 무엇 — 이 세션 Bash 도구/Git-Bash 우선 검증) + **OTEL 켜는 셸 레시피**(`CLAUDE_CODE_ENABLE_TELEMETRY=1`, `OTEL_LOGS_EXPORTER=console`을 Windows 셸에서 export하는 실제 명령).
  - 아주 작은 더미 프리픽스(고정 텍스트)로 **2콜**을 날려 OTEL `api_request` 이벤트가 **per-node(요청별)** `cache_read_input_tokens`/`cache_creation_input_tokens`를 실제로 주는지 확인(첫 콜 cache_creation>0, 둘째 콜 cache_read>0).
  - **폴백/강등 순서 기록**(research R1): OTEL per-node ✓ → 안 되면 세션 JSONL transcript `.usage` → 둘 다 per-node 안 주면 **2콜 델타 측정**(첫 콜 uncached 비용 vs 둘째 콜 비용 차이로 캐시 히트 간접 입증).
  - **강등 판정**: 강등 시 SC-002가 "노드당 cache_read>0" → "델타로 캐시 히트 입증"으로 바뀌는데 acceptance를 약화시키는지 여부를 판정·기록(사용자 합의 필요 시 표면화).
  - **byte-stable 검증체인 확정(SC-001)**: 순수 스킬에선 우리가 프리픽스를 조립하지 않고 Claude Code가 [system+tools+CLAUDE.md+SKILL.md주입]으로 만들므로, "우리가 넣은 SKILL.md 텍스트"는 해시로 확인 가능하나 "실제 캐시 프리픽스 전체"는 직접 못 본다. → **검증체인 = "SKILL.md 해시 동일 + 2콜 cache_read>0 = byte-stable 간접입증"**을 T001에서 명시 확정. (T022에서 'SKILL.md 같은데 cache_read=0'이면 원인이 CLAUDE.md/툴세트임을 즉시 좁힘.)
  - **CLAUDE.md·툴세트 불변 확인**: 프리픽스 = SKILL.md만이 아니라 system+tools+CLAUDE.md 전체. **2콜 사이에 CLAUDE.md·툴세트가 안 바뀌는지**(자동 마커 갱신·동적 도구 물기 없음) 확인을 spike 시나리오에 포함.
  - **Gate**: 관측 경로 최소 1개 확정 전까지 T004+ 진행 금지. 실측 결과 (a)OTEL per-node 여부 (b)폴백 경로 (c)Windows 셸 OTEL+Bash CLI 기동 여부를 보고.
- [x] T002 [P] 프로젝트 구조 초기화 — `skillkit/` 디렉토리 + 레포 venv(`.venv`)에 `neo4j` 드라이버 설치, `skillkit/__init__.py`. (plan Structure) ⛔ graphmcp 재사용 금지.
- [x] T003 [P] throwaway 안전 정책 확정 문서 — `spike-observability.md`에 병기 또는 주석: `NEO4J_DATABASE` 허용목록(기본 `skill`) 밖이면 **연결·모든 write·wipe 전부 거부**(단순 wipe 차단만으로 부족). (FR-011)

---

## Phase 2: Foundational — 결정론 CLI 공유 모듈 ★BLOCKING

> US2/US1/US3 모두가 쓰는 결정론 뼈대 하부. 현행 analyzer 검증 코드를 **시드로 참고하되 정제**(복붙 아님).

- [x] T004 [P] `skillkit/ids.py` — `fqn(*parts)`(빈요소 생략·`.`결합). (승계: `shared/neo4j/ids.py`) (FR-003)
- [x] T005 [P] `skillkit/props.py` — `nonempty(props)`(빈값/None 제거·0/False 유지)·`join_notes(*)`. (승계: `shared/neo4j/props.py`) (FR-003 빈값 미저장)
- [x] T006 [P] `skillkit/ndjson.py` — `node_event{op,label,labels,id,props}`·`relationship_event{op,rel_type,from,to,props}`·`phase_event`·`stream_end` (현행 형식 1:1). (승계: `ndjson_stream.py`·`graph_stream.py`) (FR-009·SC-006, contracts/ndjson)
- [x] T007 `skillkit/neo4j_store.py` — Bolt 연결 + UNWIND MERGE upsert(노드/엣지 Cypher, 라벨=antlr type·id 단일키·`SET n += nonempty`)·`ensure_schema`(UNIQUE/INDEX, idempotent)·`wipe`(DETACH DELETE). **★throwaway 가드: `NEO4J_DATABASE` 허용목록 밖이면 연결·write·wipe 전부 거부**(T003 정책). (승계: `shared/neo4j/*`) (FR-011·SC-005, contracts/neo4j) — T004·T005 의존.

---

## Phase 3: US2 — 결정론 뼈대를 한 번에 올리고 매니페스트만 (Priority: P1)

> **Goal**: antlr JSON → Neo4j 뼈대(의미 null) + 매니페스트. **Independent Test**: `skeleton` 1회 실행 → stdout=매니페스트만, Neo4j에 구조 노드/엣지 유효 적재, 실패 파일 격리.

- [x] T008 [P] [US2] `skillkit/ast_reader.py` — antlr JSON 1파일 → 노드(CodeNode/Module/Package/Variable/Constant/DataType, 라벨=`node["type"]`)·구조엣지(PARENT_OF·HAS_MEMBER·BELONGS_TO·NEXT[DBMS])·`call_sites`·`import_refs`. Framework(role 디스패치)+DBMS 트리 흡수. (승계: `antlr_json_reader.py`) (FR-003, data-model §1·§2)
- [x] T009 [P] [US2] `skillkit/reference_linker.py` — 노드 본문/initValue 식별자 매칭 → REFERENCES·INIT_BY(Pass1 동일모듈 + Pass2 import 기반 java/c/python). (승계: `reference_linker.py`) (FR-003)
- [x] T010 [US2] `skillkit/skeleton.py` — 디렉토리 전체 **한 번의 배치** 순회(ast_reader→reference_linker), 파일 실패 격리(files_ok/failed), Neo4j 뼈대 upsert(neo4j_store) + NDJSON emit + **매니페스트 조립**{nodes,edges,functions,work_queue,files_ok,files_failed,db}. (FR-001·FR-002·FR-004·SC-004, data-model §3) — T007·T008·T009 의존.
- [x] T011 [US2] `skillkit/cli.py` — 서브커맨드 진입점 `skeleton`(--analysis-dir --source-root --wipe --ndjson) → `skeleton.run()` → **stdout=매니페스트 JSON 한 줄만**(큰 AST 미포함). (FR-001·FR-004, contracts/cli) — T010 의존.
- [x] T012 [US2] 검증 — zapamcom AST로 `python skillkit/cli.py skeleton ... --wipe`(DB=skill) 실행: (a) stdout 매니페스트만 (b) Neo4j 노드 라벨=단일 antlr type·id 단일·빈값 속성 0 (Cypher 검사) (c) 2회 실행 동일 그래프(재현성). (SC-004·SC-005·SC-006, quickstart)

**Checkpoint US2**: 뼈대 그래프 + 매니페스트 확보 → US1/US3 진행 가능.

---

## Phase 4: US3 — 메인은 커서만, 상세는 그래프에서 (Priority: P2 · US1과 사실상 동시 구현)

> **Goal**: 메인 루프가 커서/매니페스트만 들고 노드 상세는 그래프 조회. 결과 노드 단위 저장/emit. **Independent Test**: 노드 늘려도 메인 컨텍스트 비례증가 0. (US1 성립의 전제 — 함께 구현)

- [x] T013 [P] [US3] `skillkit/cli.py` `context <node_id>` 서브커맨드 — 노드 1개 `NodeContext{id,label,signature,file_path,start/end_line,code_body}` stdout(읽기전용, 메인 미누적). (FR-008, data-model §5, contracts/cli) — T011 의존.
- [x] T014 [P] [US3] `skillkit/cli.py` `write <node_id> <result.json>` 서브커맨드 — 의미필드 Neo4j SET(최소형) + NDJSON node/relationship emit(노드 단위 즉시). (FR-009, contracts/cli) — T007·T011 의존.
- [x] T015 [US3] `.claude/skills/analyze-framework/SKILL.md` 오케스트레이션 골격 — 메인 루프가 매니페스트 `work_queue`를 **커서(index)만** 들고 순회, 노드 상세는 `context` 서브커맨드로만 조회(메인 컨텍스트 누적 금지), 노드당 `write`로 즉시 저장, **노드당 턴 짧게(20-block lookback 초과 방지)**. (FR-008·FR-013·SC-003) — T013·T014 의존.
- [x] T016 [US3] 검증 — 노드 수를 늘려가며 메인 루프 컨텍스트가 노드 수 비례 증가하지 않음(커서/매니페스트만) 확인. (SC-003, quickstart)

---

## Phase 5: US1 — 반복 노드 분석이 캐시를 재사용 (Priority: P1 · ★완료 관문)

> **Goal**: SKILL.md byte-stable 프리픽스로 라운드 워밍 후 노드마다 cache_read>0. **Independent Test**: 워밍 이후 전 노드 `cache_read_input_tokens>0`(T001 관측 경로). ★이 spec의 핵심 관문.

- [x] T017 [US1] `.claude/skills/analyze-framework/SKILL.md` **byte-stable 캐시 프리픽스** 작성 — 7단계 금괴 반환각 규율(현행 `prompts/framework/_common.yaml` verbatim 이식) + 오케스트레이션 지시. **가변값(타임스탬프/실행ID/날짜/모드/사용자명) 0건**. scan 프로파일·glossary 자리는 **예약(주석)만**. (FR-006·SC-001) — 금괴 원문 = `robo-data-analyzer/prompts/framework/_common.yaml`.
- [x] T018 [P] [US1] `.claude/skills/analyze-framework/references/` — 금괴 상세(logical_name 형제차별·stereotype 15풀·rules 세축 등) progressive disclosure 문서(현행 code_summary/code_rules_examples/code_table_insights 이식). (FR-006 보조)
- [x] T019 [US1] SKILL.md 라운드 배치 + 워밍 지시 — work_queue를 **임의 순서 청크(라운드)**로, 라운드 첫 노드로 캐시 워밍(cache_creation) 후 나머지가 프리픽스 재사용. 실행 중 모델/effort/도구세트 불변(Sonnet 고정). (FR-007·FR-012) — T017 의존.
- [x] T020 [US1] 노드 최소형 의미분석 호출 — context 입력으로 노드당 1콜, 결과를 `write`로 저장. **★최소형 경계 고정: 이 spec의 노드 호출 = `summary` 한 필드만 반환하는 최소 스키마.** stereotype·logical_name·rules·table_insights·given/when/then·questions는 **후속 spec**(과하게 만들지 말 것 — 캐싱 측정 목적에 필요한 딱 그만큼). (FR-005·FR-007) — T015·T019 의존.
- [x] T021 [US1] `skillkit/cli.py` `usage` 서브커맨드 — 세션 JSONL(T001 확정 경로)에서 노드별 cache 토큰 추출·집계 → `{nodes,warmed_node,all_hit}`. (FR-010, data-model §6, contracts/cli) — T001 의존.
  - **★per-node 매핑은 턴순서 아닌 node_id 조인**: 한 노드에 여러 턴(context→분석→write)·워밍·재시도·잡담 턴이 섞이므로 순서 의존 금지. `write` 서브커맨드가 처리 node_id를 타임스탬프와 함께 로그(예: `run.usage.log`)에 찍고, `usage` 파서가 그 로그와 JSONL 턴을 **타임스탬프로 조인**해 node_id를 확정.
  - **★세션 JSONL 경로 동적 탐색**: `d--work-robo/<session>.jsonl` 하드코딩 금지(작업 디렉토리 파생이라 머신/폴더 옮기면 깨짐). `~/.claude/projects/<*>/`에서 **가장 최근 수정된 .jsonl** 자동 탐색 또는 `--session-id` 인자 수용.
- [x] T022 [US1] ★완료판정 검증 — zapamcom 전 노드 분석 후 `usage`로 **워밍 노드 제외 전 노드 cache_read>0**(all_hit) 실측 + SKILL.md 가변값 0 확인(grep/해시). cache_read=0이면 프리픽스 누수 → 원인 추적. (SC-001·SC-002) — T020·T021 의존.

**Checkpoint US1**: cache_read>0 실측 = 캐싱 구조 성립 = 이 spec 완료 관문 통과.

---

## Phase 6: Polish & 검증 종합

- [x] T023 [P] quickstart.md 전 시나리오 재실행 — SC-001~006 + 재현성 일괄 확인, 결과를 `spike-observability.md`/검증 로그에 기록.
- [x] T024 [P] NDJSON 프론트 계약 대조 — run.ndjson 이벤트가 현행 형식과 1:1(node_event.labels·stream_end 등). (SC-006, contracts/ndjson)
- [x] T025 데드/정합 점검 — graphmcp 미참조 확인, 승계 코드 정제(복붙 잔재·미사용 제거), 헌법 준수(메인루프·Bash CLI·byte-stable·throwaway) 최종 self-check.

---

## Dependencies & 실행 순서

- **T001(spike) ★GATE** → 통과 후 T004+.
- **Setup(T001~T003)** → **Foundational(T004~T007)** → **US2(T008~T012)** → **US3(T013~T016)** → **US1(T017~T022)** → **Polish(T023~T025)**.
- US1은 US2(그래프)+US3(커서/context/write)+T001(관측) 의존. US3는 US1과 **사실상 동시 구현**(리뷰 #1).
- 병렬 [P]: T002/T003, T004/T005/T006, T008/T009, T013/T014, T018, T023/T024.

## MVP 범위

- **최소 MVP = T001 + Foundational + US2 + US1 핵심(T017·T019·T020·T021·T022)** — "뼈대 적재 + cache_read>0 실측"으로 이 spec의 존재 이유(캐싱 성립)를 증명. US3는 US1과 함께.

## Acceptance 매핑 요약

| SC | 태스크 |
|---|---|
| SC-001 byte-stable | T017·T022 |
| SC-002 cache_read>0 (★) | T001·T019·T020·T021·T022 |
| SC-003 커서만 | T013·T015·T016 |
| SC-004 배치·격리 | T010·T012 |
| SC-005 스키마 유효 | T007·T012 |
| SC-006 NDJSON | T006·T024 |
| SC-007 캐시히트 0.1× 비용 | T022 (fresh_input 2토큰 vs cache_read 838k 실측) |
| 재현성 | T012 |
