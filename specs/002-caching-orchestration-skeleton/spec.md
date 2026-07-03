# Feature Specification: 캐싱 구조 + 오케스트레이션 뼈대 (순수 skill 메인 루프)

**Feature Branch**: `002-caching-orchestration-skeleton`

**Created**: 2026-07-03

**Status**: Draft

**Supersedes**: `001-framework-slice` — 001은 폐기 접근(서브에이전트 의미루프·파서=MCP·전속성 누락) 위에 작성됨. 이 spec은 헌법 v2.0.0(순수 스킬 메인 루프·Bash 번들 CLI·byte-stable 캐시 프리픽스)에 맞춰 그 토대를 재구성한다. 001의 검증된 결정론 규칙(뼈대 적재·NDJSON 형식·throwaway DB 안전)은 승계하되, 서브에이전트/MCP 축은 폐기한다.

**Input**: 착수 순서 1번(핸드오프 §20). Claude Code 스킬의 메인 루프가 오케스트레이터가 되어, 결정론 뼈대(파싱→구조적재)를 Bash 번들 CLI로 Neo4j에 올리고, 노드 의미분석 루프를 byte-stable 캐시 프리픽스 + offload(메인=커서만) + 배치 라운드로 돌리는 "캐싱 구조 + 오케스트레이션 뼈대"를 세운다. 이후 모든 최적화(scan·1콜 구조화출력·glossary)가 이 토대 위에 얹힌다. 단일근거 = `docs/HANDOFF-순수skill-analyzer-2026-07-02.md`, 헌법 = `.specify/memory/constitution.md` v2.0.0.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - 반복 노드 분석이 캐시를 재사용한다 (Priority: P1)

분석가가 Framework 소스 폴더를 지정해 스킬을 발동하면, 스킬이 노드를 하나씩 의미분석하는 동안 **불변 규율(SKILL.md 금괴)은 캐시에 한 번만 올라가고 이후 모든 노드가 그 캐시를 재사용**한다. 그 결과 노드가 수백~수만 개여도 반복분(공통 지침) 비용이 노드마다 풀가격으로 계산되지 않는다.

**Why this priority**: 이 spec의 존재 이유. 캐시가 실제로 재사용되지 않으면(프리픽스에 가변값이 새면) 이후 scan·1콜 구조화출력·glossary 최적화가 전부 무의미하다. 토큰의 기반이다.

**Independent Test**: throwaway DB에 뼈대를 올린 뒤 노드 2개 이상을 의미분석 → 워밍(첫 호출) 이후 각 노드 호출의 응답 사용량에서 `cache_read_input_tokens > 0`이 실측되는지 확인. 이 하나만으로 "캐싱 구조가 선다"를 증명한다.

**Acceptance Scenarios**:

1. **Given** 뼈대가 적재된 throwaway 그래프와 byte-stable 캐시 프리픽스, **When** 라운드의 첫 노드로 캐시를 데운 뒤 나머지 노드를 분석, **Then** 첫 노드 이후 모든 노드 호출에서 `cache_read_input_tokens > 0`이 관측된다.
2. **Given** 같은 대상, **When** 스킬을 두 번 실행해 캐시 프리픽스(SKILL.md + 프로파일 자리) 텍스트를 비교, **Then** 두 실행의 프리픽스가 **byte 단위로 동일**하다(타임스탬프·실행ID·날짜·모드·사용자명 등 가변값 0건).
3. **Given** 캐시 프리픽스에 실수로 가변값이 섞인 상태, **When** 노드를 분석, **Then** `cache_read`가 0으로 떨어져 회귀가 즉시 드러난다(측정이 가드 역할을 한다).

---

### User Story 2 - 결정론 뼈대를 한 번에 올리고 매니페스트만 받는다 (Priority: P1)

분석가가 소스 폴더를 지정하면, **Bash 번들 CLI가 AST를 한 번의 배치로 파싱·구조적재**해 Neo4j 뼈대(의미 null)를 만들고, 스킬에는 **매니페스트(노드 수·엣지 수·작업 큐)만** 돌려준다. 큰 AST/JSON은 스킬(메인 루프) 컨텍스트에 올라가지 않는다.

**Why this priority**: 큰 산출물을 컨텍스트에 올리면 메인이 폭발하고 캐시가 무너진다. 뼈대 적재는 캐싱 루프의 입력 전제이므로 P1이다.

**Independent Test**: 대상 폴더로 뼈대 CLI를 실행 → 반환값이 매니페스트(nodes/edges/work_queue)뿐이고 AST 본문이 스킬 컨텍스트에 없는지, Neo4j에 구조 노드·엣지가 적재됐는지 확인.

**Acceptance Scenarios**:

1. **Given** AST가 준비된 Framework 대상, **When** 뼈대 CLI를 한 번 호출, **Then** 파일 낱개 반복 없이 전체가 배치로 적재되고 매니페스트만 stdout으로 반환된다.
2. **Given** 파싱 실패 파일이 섞인 대상, **When** 뼈대 CLI를 실행, **Then** 실패 파일만 격리되고 나머지 적재는 완료된다.
3. **Given** 적재된 그래프, **When** 노드 라벨·식별키·구조 엣지를 검사, **Then** 라벨=antlr TYPE 단일, 식별키=`id` 단일, 빈값 속성 미저장이며 구조 엣지(포함·순서·참조)가 현행 스키마에 유효하다.

---

### User Story 3 - 메인은 커서만 들고 상세는 그래프에서 (Priority: P2)

의미분석이 진행되는 동안 **메인 루프는 진행 위치(커서)와 매니페스트만** 보유하고, 노드 상세(본문·요약·관계)는 그래프에서 그때그때 조회한다. 분석 결과는 노드 단위로 Neo4j에 저장되고 NDJSON으로 방출된다.

**Why this priority**: 요약 한 줄도 수만 번 누적되면 메인이 터진다. 커서-only가 캐시 warm 유지와 컨텍스트 무폭발의 전제다. **US1(cache_read>0)이 성립하려면 커서-only가 사실상 선행돼야 한다** — 메인이 노드 상세를 쌓으면 프리픽스가 밀려 캐시가 깨진다. 측정 관문은 US1이라 P2로 두지만, **US1과 사실상 동시 구현**한다(별도 통과 대상이 아니라 US1의 전제).

**Independent Test**: 노드 수를 늘려가며 실행 → 메인 루프의 누적 컨텍스트가 노드 수에 비례해 커지지 않고(커서·매니페스트만), 노드 상세가 메인에 쌓이지 않는지 확인.

**Acceptance Scenarios**:

1. **Given** work_queue가 있는 실행, **When** 라운드를 진행, **Then** 메인은 커서(인덱스)만 전진하고 노드 상세는 그래프 조회로만 접근한다.
2. **Given** 노드 1건 분석 완료, **When** 결과를 반영, **Then** Neo4j에 저장되고 NDJSON node/relationship 이벤트가 현행 프론트 계약 형식으로 방출된다.

---

### Edge Cases

- 파싱 실패 파일이 있을 때: 해당 파일만 격리되고 배치 전체가 중단되지 않는다(US2-2).
- 캐시 프리픽스에 가변값이 새면: `cache_read`가 0으로 떨어져 회귀가 즉시 드러난다(US1-3) — 조용히 넘어가지 않는다.
- 캐시 프리픽스 최소 크기(1,024 토큰) 미달 시: 캐시가 안 붙을 수 있으므로 프리픽스가 그 이상인지 확인한다.
- 노드 수가 매우 많을 때: 메인은 커서만 들어 컨텍스트가 노드 수에 비례해 커지지 않는다(US3).
- 대상 폴더에 DBMS 언어가 섞여 있을 때: 이번 spec은 Framework 한 전략으로만 돌며 DBMS는 범위 밖.
- (실측 게이트) 격리에 fork를 쓸 경우: fork에서도 `cache_read > 0`이 찍히는지 별도 확인한다 — 안 찍히면 fork 대신 inline+offload로 간다.
- **20-block lookback 초과 시**: 한 노드 분석에서 tool_use/tool_result가 20블록 넘게 쌓이면 다음 프리픽스가 캐시를 못 찾고 silent miss가 난다. **노드당 턴을 짧게 끊어 20블록 초과 누적을 방지**한다 — 이래야 큰 함수에서 `cache_read`가 뚝 떨어질 때 원인 추적이 빠르다. (zapamcom은 작아 안 걸릴 수 있으나 규율로 명시.)

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: 결정론 뼈대(파싱→구조적재)는 **Bash로 부르는 번들 CLI**로 노출해야 하며(MUST), MCP 툴로 노출하지 않는다(MUST NOT). 스크립트 코드는 컨텍스트에 올리지 않고 stdout(매니페스트)만 반환한다.
- **FR-002**: 뼈대 CLI는 대상 전체를 **한 번의 배치**로 파싱·적재하고(파일 낱개 반복 금지), 파일 단위 실패는 격리한다.
- **FR-003**: 뼈대 적재는 노드를 **antlr TYPE 단일 라벨 + 단일 `id` 키 + 빈값 미저장**으로 저장하고, 구조 엣지(포함·순서·참조: PARENT_OF·HAS_MEMBER·BELONGS_TO·NEXT·REFERENCES·INIT_BY 등)를 현행 스키마에 유효하게 만든다.
- **FR-004**: 스킬(메인 루프)은 뼈대 CLI로부터 **매니페스트(노드 수·엣지 수·작업 큐)만** 받는다. 큰 AST/JSON은 메인 컨텍스트에 적재하지 않는다.
- **FR-005**: 의미분석은 **Claude Code 스킬의 메인 루프**가 수행한다(MUST). 서브에이전트에 의미분석을 위임하지 않으며(MUST NOT), 별도 direct-API 하니스로 만들지 않는다(MUST NOT).
- **FR-006**: SKILL.md(7단계 금괴 규율)를 포함한 **캐시 프리픽스는 byte-stable**해야 한다(MUST). 타임스탬프·실행ID·날짜·모드·사용자명 등 가변값을 프리픽스에 넣지 않는다(MUST NOT). 실행 중 툴 세트 변경·모델 스위치도 금지한다.
- **FR-007**: 노드 의미분석은 **라운드 배치 + 워밍**으로 돈다 — 라운드 첫 노드로 **캐시를 데운 뒤** 나머지가 그 프리픽스를 재사용한다. **이 spec의 라운드 배치 순서는 임의를 허용한다**(캐시 재사용 증명은 순서와 무관). 위상정렬(CALLS 잎→뿌리 bottom-up)은 링킹(④) 결과에 의존하므로 **이 spec 범위 밖**(후속 spec) — 여기서 요구하면 링킹 spec과 순환 의존이 생긴다.
- **FR-008**: 메인 루프는 **커서(work_queue 인덱스)만** 보유하고, 노드 상세는 그래프에서 조회한다(MUST). 노드 상세를 메인 컨텍스트에 누적하지 않는다.
- **FR-009**: 분석 결과는 **노드 단위로 즉시** Neo4j에 저장되고 NDJSON(node/relationship/phase + 종료 센티넬)으로 현행 프론트 계약 형식으로 방출된다.
- **FR-010**: 각 노드 의미분석 호출의 토큰 사용량에서 **`cache_read_input_tokens`를 측정·기록**해야 한다(MUST) — 이 측정이 캐싱 성립의 완료 판정이자 회귀 가드다.
- **FR-011**: 실행은 **throwaway Neo4j DB(예: `skill`) + 명시적 동의** 하에서만 하며(MUST), 실데이터 `neo4j` DB에는 보호 가드를 둔다. 현행 analyzer 서비스(5502)는 띄우지 않는다.
- **FR-012**: 모델은 **한 세션 한 모델(Sonnet 고정)**로 돌며 실행 중 모델을 바꾸지 않는다(MUST NOT — 캐시 깸).
- **FR-013**: 노드당 분석 턴을 **짧게 끊어** tool_use/tool_result가 프리픽스 lookback(20 blocks)을 초과 누적하지 않게 한다(MUST) — 초과 시 프리픽스가 silent 캐시 미스가 난다.

*이 spec의 의미분석 호출은 "캐싱이 붙고 재사용되는 구조"를 증명하는 최소 형태로 충분하다. 1콜 구조화출력 전 필드 스키마 품질·scan 프로파일 내용·glossary는 후속 spec에서 이 프리픽스 자리 위에 얹는다.*

### Key Entities *(include if feature involves data)*

- **캐시 프리픽스**: 노드마다 재사용되는 불변 텍스트(SKILL.md 금괴 + 이후 확장될 scan 프로파일·glossary 자리). byte-stable이 정체성.
- **매니페스트**: 뼈대 CLI가 반환하는 최소 요약(노드 수·엣지 수·work_queue). 메인이 드는 유일한 큰 입력.
- **커서**: 메인이 진행을 관리하는 최소 상태(work_queue 인덱스). 상세는 그래프에.
- **구조 노드/엣지**: 소스의 파일·함수·구문 등(antlr TYPE 라벨·`id` 식별) + 포함·순서·참조 관계. 의미 필드는 이 단계에서 비어 있음.
- **토큰 사용량 기록**: 노드별 호출의 input/output/`cache_read` — 캐싱 실측의 근거.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001 (Acceptance a — byte-stable)**: 우리가 넣은 SKILL.md(금괴) 텍스트가 두 실행에서 **byte 단위로 100% 동일**하다(가변값 0건). ★ 단 순수 스킬에선 실제 캐시 프리픽스를 우리가 조립하는 게 아니라 Claude Code가 [system+tools+CLAUDE.md+스킬주입] 순으로 만든다 — 따라서 **byte-stable을 최종 입증하는 것은 텍스트 비교(SC-001)가 아니라 그 결과로 `cache_read>0`(SC-002)이 찍히는 것**이다. SC-001(텍스트 동일)은 원인, **SC-002(cache_read>0)는 결과**로 묶어 판정한다(텍스트만 같고 정작 캐시가 안 붙는 함정을 SC-002가 잡는다).
- **SC-002 (Acceptance b — cache_read>0)**: 라운드 워밍 이후 **분석 노드의 100%에서 `cache_read_input_tokens > 0`**이 실측된다 **(라운드 첫 워밍 노드는 제외 — 캐시를 쓰는 노드라 cache_read=0이 정상)**. (fork 사용 시 fork에서도 동일 확인.) 이것이 SC-001의 실측 입증이자 프리픽스 회귀 가드다.
  - ※ **warm 머신 각주(실측 확정)**: base 프리픽스가 세션 간 TTL(≤1h) 내 warm인 머신에서는 **literal 워밍 노드(cache_read=0)가 존재하지 않는다** — 첫 노드도 즉시 cache_read>0. 실제로 002 실측에서 38/38 노드가 cache_read>0이었고 별도 fresh 세션 turn1도 cache_read=18198였다. 즉 "cache_read=0인 워밍 노드를 제외"는 cold(TTL 만료·최초) 프리픽스에서만 해당하며, warm 실전에선 첫 invoke부터 싸다(cold 페널티 없음). cache_creation→cache_read 전이 메커니즘은 T001 더미 2콜 + 세션 JSONL cache_creation 컬럼으로 입증됨.
- **SC-003 (Acceptance c — 커서만)**: 노드 수를 N배로 늘려도 메인 루프의 누적 컨텍스트가 **노드 수에 비례해 커지지 않는다**(커서·매니페스트만 보유, 노드 상세 누적 0).
- **SC-004**: 뼈대 적재가 **한 번의 배치로 완주**하며, 파싱 실패 파일이 있어도 나머지는 완료된다(부분 실패 격리 100%).
- **SC-005**: 적재된 구조 노드가 **현행 Neo4j 스키마에 유효**하다(라벨=단일 TYPE, 식별키=`id`, 빈값 속성 0건).
- **SC-006**: NDJSON 스트림이 현행 프론트 계약과 **형식 일치**해, 기존 프론트가 코드 변경 없이 뼈대·갱신 이벤트를 렌더한다.
- **SC-007**: 반복분(공통 지침) 재사용으로 캐시 히트 구간의 프리픽스 비용이 **첫 호출 대비 현저히(0.1× 근처) 낮게** 측정된다.

## Assumptions

- 첫 대상 = `data/source/zapamcom`(C 절차형, Framework 전략). AST는 이미 `data/analysis/zapamcom/*.json`에 존재하므로 이번 spec의 파싱은 **기존 파서 산출/파서 jar 재사용**을 허용한다(파서 Spring 제거·warm JVM 데몬화는 범위 밖).
- Neo4j 고정 스키마·NDJSON 이벤트 계약은 현행과 동일하게 유지한다(프론트·catalog 무변경).
- 결정론 뼈대 적재·구조 엣지 알고리즘은 현행 analyzer의 검증된 규칙(step2 load_ast + reference_linker)을 시드/승계할 수 있다.
- 실행 환경 = 사용자의 로컬 Claude Code(이 세션). 결정론 도구는 Bash 번들 CLI로 로컬 실행한다.
- 이 spec의 의미분석 호출은 캐싱 측정이 목표이며, 완전한 의미 품질은 후속 spec에서 확보한다.

## Dependencies

- Claude Code(실행 주체, 메인 루프 캐싱) + 로컬 Neo4j(throwaway `skill` DB).
- 파서: 기존 ANTLR 산출(`data/analysis/`) 또는 파서 jar(`antlr-code-parser/target/parser-*.jar`).
- 모델: Sonnet(한 세션 한 모델).

## Out of Scope (이번 spec)

- ③ scan 2모드(scan-structure/scan-domain) 완성 — 별도 spec(착수 2번).
- ⑥ 1콜 구조화출력 전 필드 스키마 품질 + glossary 가로연결 — 별도 spec(착수 3번).
- ② ⑤ 참조엣지·컨텍스트 풍부화(module_intent·테이블 샘플·one_liner·compacted body) — 별도 spec(착수 4번).
- **라운드 위상정렬**(CALLS 잎→뿌리 bottom-up) — 이 spec은 **임의 배치**로 캐시 재사용만 증명. 위상정렬은 링킹(④) 결과 의존이라 후속 spec(착수 4번). (plan Constitution Check에서 명시 확정.)
- ⑦ 후처리(Leiden 군집·health·embed·module 요약) — 별도 spec(착수 5번).
- DBMS 전략 / 파서 Spring 제거·warm JVM MCP 데몬화 / 프론트엔드 변경.
- 적용 CLI를 1개 generic으로 둘지 2개로 둘지의 확정(plan에서 결정 — 헌법 TODO(APPLY_TOOL_SHAPE)).
