# Feature Specification: Framework 분석 첫 슬라이스 (순수 skill)

**Feature Branch**: `001-framework-slice`

**Created**: 2026-07-02

**Status**: Draft

**Input**: Framework 전략 소스 폴더를 순수 skill(Claude Code)로 분석해 현행 Neo4j 스키마에 유효한 설계 그래프와 NDJSON 스트림을 생산한다. 사내 GPU LLM을 쓰지 않고 Claude가 의미분석을 담당한다. 단일 근거 = `docs/legacy-analyzer-pure-skill-mcp.html`, 헌법 = `.specify/memory/constitution.md`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Framework 소스 → 유효한 설계 그래프 (Priority: P1)

분석가가 Framework 소스 폴더(첫 대상 = `data/source/zapamcom`)를 지정하면, 순수 skill이 스스로 순회·분석하여 **현행 Neo4j 스키마에 맞는 설계 그래프**(구조 뼈대 + 의미)를 만든다. 결과는 기존 프론트엔드가 그대로 렌더할 수 있어야 한다. 사내 Qwen 서비스는 관여하지 않고 Claude가 의미(요약·규칙·역할)를 채운다.

**Why this priority**: 이 슬라이스의 존재 이유. 구조=도구·의미=Claude 분리가 실제로 유효한 그래프를 만드는지가 전체 전환의 관문이다.

**Independent Test**: `data/source/zapamcom`를 대상으로 Framework skill을 발동 → throwaway Neo4j에 그래프 적재 → (a) 노드 라벨/`id`/속성이 스키마에 유효하고 (b) 함수·호출·테이블 R/W 구조가 원문과 일치하며 (c) 각 노드에 의미 필드(summary·stereotype·rules 등)가 채워졌는지 확인. 이 하나만으로도 "유효 그래프" 가치를 증명한다.

**Acceptance Scenarios**:

1. **Given** Framework 소스 폴더와 빈 throwaway 그래프, **When** Framework skill을 발동, **Then** 그래프에 구조 노드/엣지가 적재되고 의미 필드가 null이 아니게 채워진다.
2. **Given** 분석 완료된 그래프, **When** 노드 라벨·`id`·속성을 검사, **Then** 라벨은 소스의 antlr TYPE(UPPER_SNAKE) 단일, 식별키는 `id` 단일, 빈값 속성은 저장되지 않는다.
3. **Given** 원문 소스, **When** 그래프의 CALL·READS/WRITES 엣지를 원문과 대조, **Then** 결정론 링킹 결과가 원문과 일치한다(환각 엣지 0, 누락 최소).

---

### User Story 2 - 실시간 스트리밍으로 진행 렌더 (Priority: P2)

분석이 진행되는 동안 그래프가 **완성 단위부터 실시간(NDJSON)으로** 방출되어, 프론트가 처음부터 끝까지 진행 상황을 렌더한다. 구조 뼈대는 먼저, 의미는 채워지는 대로 스트림된다.

**Why this priority**: 프론트 계약(NDJSON) 보존이 "프론트 무변경" 전제를 지키는지 확인한다.

**Independent Test**: 분석 실행 중 NDJSON 스트림을 수신해 `node_event`·`relationship_event`·`phase_event`가 현행 프론트가 소비하는 형식과 1:1 일치하는지 검증.

**Acceptance Scenarios**:

1. **Given** 실행 중인 분석, **When** NDJSON 스트림을 수신, **Then** 구조 뼈대 이벤트가 먼저 흐르고 의미 필드가 채워질 때 갱신 이벤트가 뒤따른다.
2. **Given** 스트림 종료, **When** 종료 이벤트를 확인, **Then** 현행과 동일한 종료 센티넬로 정상 종료된다.

---

### User Story 3 - 숨은 테이블 접근의 발견 링킹 (Priority: P3)

코드에 테이블이 직접 드러나지 않는 Framework 특성상, skill이 **패턴을 1회 발견**(시드 패턴 출발점)하고 그 패턴을 **결정론 도구로 전 파일에 적용**해 숨은 R/W 엣지를 그래프에 넣는다. 정규식이 놓친 잔여만 다시 에이전트가 처리한다.

**Why this priority**: Framework가 DBMS와 다른 유일한 축(발견 ON)이 실제로 동작하는지 확인. 단, 첫 대상(zapamcom, C 절차형)은 발견 부담이 작아 후속 Java 대상에서 본격 검증한다.

**Independent Test**: skill이 산출한 패턴을 전 파일에 적용한 R/W 엣지가, 같은 패턴 재적용 시 **동일하게 재현**되는지(비결정성 0) 확인.

**Acceptance Scenarios**:

1. **Given** 숨은 테이블 접근이 있는 소스, **When** 발견→적용→잔여 파이프라인을 실행, **Then** 적용 단계는 결정론적이어서 재실행 시 동일한 엣지를 낸다.

---

### Edge Cases

- 파싱 실패 파일이 있을 때: 해당 파일만 격리되고 배치 전체가 중단되지 않는다.
- 의미분석이 근거를 못 찾을 때: 규칙을 지어내지 않고 **질문(Question)**으로 남긴다.
- 노드 수가 많아 컨텍스트가 커질 때: 메인은 커서만 들고 상세는 그래프에서 조회 — 컨텍스트가 폭발하지 않는다.
- 대상 폴더에 DBMS 언어가 섞여 있을 때: 이번 슬라이스는 Framework 전략 한 가지로만 돌며 DBMS는 범위 밖.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: skill은 Framework 소스 폴더를 대상으로 **한 번의 파싱 요청으로 전체를 배치 처리**해 구조 뼈대를 그래프에 적재해야 한다(파일 낱개 반복 금지).
- **FR-002**: 파싱 산출(큰 AST/JSON)은 Claude 컨텍스트에 올리지 않고, skill은 **매니페스트(노드 수·엣지 수·작업 큐)만** 받는다.
- **FR-003**: 구조(호출·테이블 R/W·포함·순서) 링킹은 **결정론 도구가 강제**하며 Claude가 직접 만들지 않는다. Framework 링킹은 발견(에이전트)→적용(결정론)→잔여(에이전트) 순서를 따른다.
- **FR-004**: 의미분석(요약+stereotype+logical_name / table_insights / rules+examples+questions)은 **Claude 서브에이전트**가 수행하며, 제공된 구조 사실에만 근거하고 근거 없는 규칙을 지어내지 않는다.
- **FR-005**: 노드는 **소스 antlr TYPE(UPPER_SNAKE) 단일 라벨 + 단일 `id` 키**로 저장하고, **빈값 속성은 저장하지 않는다**.
- **FR-006**: 결과는 **NDJSON으로 실시간 방출**되며 현행 프론트가 소비하는 이벤트 형식(node/relationship/phase + 종료 센티넬)과 일치해야 한다.
- **FR-007**: 메인 에이전트는 노드 상세를 보유하지 않고 **커서(진행 위치)만** 들며, 서브에이전트는 **요약만** 반환하고 상세는 그래프에 직접 쓴다.
- **FR-008**: 후처리(군집화·건강도)는 **LLM 없이 결정론**으로 수행한다.
- **FR-009**: 실행은 **throwaway Neo4j DB + 명시적 동의** 하에서만 하며, 현행 analyzer 서비스는 띄우지 않는다.
- **FR-010**: 분석 스킬은 **Framework 전략 하나로만** 실행되며 DBMS 전략과 섞이지 않는다.

### Key Entities *(include if feature involves data)*

- **구조 노드**: 소스의 파일·함수·구문 등. 종류(antlr TYPE)를 라벨로, `id`로 식별. 구조 단계에선 의미 필드가 비어 있음.
- **의미 산출**: 노드에 붙는 요약·stereotype·logical_name, 그리고 규칙(Rule)·예시(Example)·질문(Question) 및 그 연결.
- **테이블/컬럼 + R/W 관계**: 소스가 접근하는 데이터. Framework에선 발견 후 결정론 적용으로 연결.
- **작업 큐/커서**: 메인이 진행을 관리하는 최소 상태(그래프에 기록).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: `data/source/zapamcom` 전체가 한 번의 실행으로 완주하며, 파싱 실패 파일이 있어도 나머지는 완료된다(부분 실패 격리 100%).
- **SC-002**: 적재된 그래프의 **모든 구조 노드가 스키마에 유효**하다(라벨=단일 TYPE, 식별키=`id`, 빈값 속성 0건).
- **SC-003**: **모든 분석 대상 노드에 의미 필드가 채워진다**(summary 비어 있는 노드 0건; 근거 없는 경우는 질문으로 대체).
- **SC-004**: 원문 대조 표본에서 CALL·READS/WRITES 구조가 **원문과 일치**한다(환각 엣지 0건).
- **SC-005**: NDJSON 스트림이 현행 프론트 계약과 **형식 일치**해, 기존 프론트가 코드 변경 없이 그래프를 렌더한다.
- **SC-006**: 발견 링킹의 **적용 단계는 재실행 시 동일 결과**를 낸다(비결정성 0).
- **SC-007**: 의미분석 품질이 현행(사내 Qwen) 산출과 표본 비교에서 **동등 이상**(사람 검토 표본 기준).

## Assumptions

- 첫 대상 = `data/source/zapamcom`(C 절차형, Framework 전략). AST는 이미 `data/analysis/zapamcom/*.json`에 존재하므로, 이번 슬라이스의 파싱은 **기존 파서 산출/파서 jar 재사용**을 허용한다(Spring 제거·warm JVM 데몬화는 범위 밖·후속).
- Neo4j 고정 스키마·NDJSON 이벤트 계약은 현행과 동일하게 유지한다(프론트·catalog 무변경).
- 결정론 링킹·후처리의 알고리즘은 현행 analyzer의 검증된 규칙을 시드/승계할 수 있다.
- 실행 환경 = 사용자의 로컬 Claude Code(이 세션). MCP 도구는 로컬에서 뜬다.

## Dependencies

- Claude Code(실행 주체) + 로컬 Neo4j(throwaway DB).
- 파서: 기존 ANTLR 산출(`data/analysis/`) 또는 파서 jar(`antlr-code-parser/target/parser-*.jar`).

## Out of Scope (이번 슬라이스)

- DBMS 전략(별도 슬라이스).
- 파서 Spring 제거 + warm JVM MCP 데몬화(첫 슬라이스는 기존 산출/jar 재사용).
- 프론트엔드 변경.
- 적용 툴을 1개 generic으로 둘지 2개로 둘지의 확정(plan에서 결정 — 헌법 TODO(APPLY_TOOL_SHAPE)).
