# Feature Specification: scan 2모드 + 결정론 링킹

**Feature Branch**: `003-scan-two-modes-linking`

**Created**: 2026-07-03

**Status**: Draft

**Input**: 착수 순서 2번 — ③ scan(발견) + ④ 링킹(적용). spec 002(캐싱 뼈대) 위에 append(supersede 아님). 방향은 핸드오프에서 사용자 확정: scan 처음부터 2모드, 자기보정 verify 루프, scan 프로파일을 002 예약 프리픽스 자리에 승격, 완료관문 = 정답지(레거시 analyzer) 대비 CALLS/READS/WRITES 링킹 정확도 + 캐싱 유지.

---

## 배경 (왜 이 기능인가)

002는 **뼈대**를 세웠다 — 구조 노드(FILE·FUNCTION·DEFINE·GLOBAL_VARIABLE·PACKAGE)·구조 엣지(HAS_MEMBER·BELONGS_TO)·참조 엣지(REFERENCES·INIT_BY)·노드당 요약. 정답지 대비 이 구조는 완벽 일치했다. 그러나 **호출관계(CALLS)·테이블 입출력(READS/WRITES)은 0**이었다 — 이것들은 "이 프레임워크가 어떻게 생겼는지"를 **먼저 발견(scan)**해야 만들 수 있기 때문이다. 슬라이스가 scan을 통째로 빼서 "call 접두사 하드코딩(막무가내)·notes 없음"이 파생됐다.

003은 그 발견 단계와 그것을 소비하는 결정론 링킹을 얹어, 정답지의 CALLS·READS·WRITES를 재현한다.

## 일관성 축 (헌법 v2.0.0 고정 — 깨지 말 것)

- **발견(의미) = Claude 메인 루프**, 딱 1회. 네이티브 도구(ls/grep/read/glob) + Bash verify CLI. 서브에이전트·direct-API 하니스·MCP 금지.
- **적용(결정론) = skillkit Bash CLI**, LLM 0회. call 분류·테이블 R/W·verify는 전부 코드.
- **출력 전속성**: 현행 Neo4j 스키마·NDJSON 100% 재현(프론트 무변경).
- **throwaway DB만**: `NEO4J_DATABASE=skill` 밖이면 전거부. 실데이터 `neo4j` DB는 정답지로 **읽기전용** 대조만.
- **범용성**: 모든 지침·프롬프트·예시는 분석 대상(zapamcom)에 국한 금지. 대표 제네릭 = 주문/결제('PAID'=결제완료, 'CARD'/'BANK'). 여러 프레임워크(ProFrame·MyBatis·JPA·OFBiz)를 대등하게 예시.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — scan-structure 발견 + 호출 링킹 (CALLS 재현) (Priority: P1)

분석가가 프레임워크 소스에 대해 스킬을 돌리면, 메인 루프가 코드를 훑어 **프레임워크 런타임 함수 목록**과 **호출 wrapper**를 발견하고, 결정론 링킹이 그 발견을 소비해 **진짜 호출관계(CALLS)만** 그래프에 남긴다(프레임워크 잡음·표준 라이브러리는 드롭, 외부 모듈 호출은 external stub).

**Why this priority**: 슬라이스 "call 막무가내"의 근본 원인이 바로 이 발견 부재였다. CALLS는 정답지 대비 가장 큰 빈칸(52)이자, 이후 ⑥ 의미분석의 세로 문맥연결(caller→callee)의 뼈대다. 이것 하나만으로도 "호출관계 재현"이라는 독립 가치가 선다.

**Independent Test**: zapamcom에 scan-structure → call 링킹을 돌린 뒤, `tools/compare_ground_truth.py --entity zapamcom --edge CALLS`로 정답지(DB neo4j)와 양방향 차집합을 실측한다. 내부 CALLS 집합이 정답지와 일치하고, 호출됐지만 정의 안 된 외부 모듈(zapamcom10020/10040/10050/10120/10130/10134/10300)에 대해 external stub이 생성됨을 확인한다.

**Acceptance Scenarios**:

1. **Given** 002 뼈대가 적재된 skill DB와 프레임워크 함수 목록을 가진 scan 프로파일, **When** call 분류(5순위: internal→wrapper→stdlib드롭→framework드롭→external)를 돌리면, **Then** 프로젝트 내부 루틴 호출은 `CALLS{internal}`, 프레임워크 런타임 함수(예: `PFM_*`/`mpfm_*`/`PRINT_*` glob)와 표준 라이브러리는 드롭, 그 외는 `CALLS{external}` + `:FUNCTION:EXTERNAL` stub으로 정합된다.
2. **Given** scan이 발견한 호출 wrapper(`{wrapper, callee_from}`), **When** wrapper 호출을 만나면, **Then** 라인 본문에서 첫 인자를 추출해 내부 모듈이면 `CALLS{internal}`(엔트리 함수 정식 id), 아니면 `CALLS{external}`로 재분류한다(추출 실패는 `wrapper_unresolved`로 집계 = 조용한 실패 금지).
3. **Given** scan 프로파일에 wrapper 절이 있는데 비었거나 framework 목록에 프로젝트 자기 함수가 혼입됨, **When** 발견 단계, **Then** 가드가 경고를 표면화한다(모듈 간 호출 손실·자기 호출 소멸 방지).

---

### User Story 2 — 테이블 R/W 링킹 + 자기보정 verify 루프 (READS/WRITES 재현) (Priority: P2)

메인 루프가 "이 정규식이면 테이블 접근을 잡을 것 같다"고 제안하면, 결정론 verify가 **실제 링킹 엔진 그대로** 소스에 돌려 매치·해소 결과를 실측해 돌려주고, 메인 루프는 그 실측을 보고 커버리지가 낮거나 이상한 매치가 있으면 정규식을 고쳐 다시 검증한다. 충분해지면 그 정규식을 적용해 READS/WRITES를 만든다. 남은 미해결은 잔여 루프로 공통 패턴을 더 발견한다.

**Why this priority**: 이 자기보정 루프가 "하드코딩 임계값이 아니라 실측 위 판단"이라는 이 프로젝트의 핵심 방식이다. verify == 실제 링킹 엔진이라 "됐다고 착각(환각)"이 불가능하다. READS/WRITES는 ⑥ 의미분석의 테이블 그라운딩 재료다.

**Independent Test**: zapamcom에 scan-structure의 테이블 패턴을 verify 루프로 확정한 뒤 적용하고, `compare_ground_truth.py --edge READS --edge WRITES`로 정답지와 교집합·누락·과다를 실측한다. 겹치지 않는 항목은 전부 "분석 범위 밖(external)" 또는 "잔여 미해결(로그됨)"으로 설명돼 원인불명 불일치가 0이어야 한다.

**Acceptance Scenarios**:

1. **Given** 명명 그룹 `(?P<entity>...)`·`(?P<op_token>...)`을 가진 후보 정규식, **When** verify CLI를 호출하면, **Then** 매치 건수·R/W 엣지 건수·미해결 건수 + 해소 샘플(entity·op_token·DDL 테이블 해소 [O]/[X])을 리포트한다. `(?P<entity>)` 누락은 `MISSING_GROUP`, 문법 오류는 `INVALID_REGEX`로 거부한다.
2. **Given** verify 통과한 정규식과 `op_mappings`(token→표준 SQL op)·`ddl_transform`(as_is/camel_to_snake_upper/snake_to_camel + fallback_prefixes), **When** 적용하면, **Then** entity→DDL 테이블 해소 후 op_token→op→R/W(SELECT=READ, INSERT/UPDATE/DELETE=WRITE, R/W는 코드가 자동)로 `READS`/`WRITES` 엣지를 만든다.
3. **Given** 결정론 R/W가 못 푼 잔여 케이스 샘플, **When** 잔여 루프가 공통 패턴을 발견→verify→누적 적용하면, **Then** 라운드마다 진전(해소된 case_id 집합 변화)을 측정해 순-신규가 없으면 종료한다(최대 라운드 캡 — 무한 루프 방지).
4. **Given** 끝내 못 맞추는 패턴, **When** 발견 종료, **Then** 지어내지 않고 패턴을 비우고 `no_match_reason`에 사유를 남긴다(조용한 실패 금지).

---

### User Story 3 — scan-domain glossary 씨앗 + 프로파일 프리픽스 승격 (캐싱 유지) (Priority: P3)

메인 루프가 코드를 훑으며 이 시스템이 "무슨 업무"인지 — 도메인 주제·상태코드·명명규칙·비즈니스 어휘 — 를 **씨앗 수준으로 1회** 발견한다(Framework·DBMS 공통, DBMS도 1회). scan 산출(codebase_notes·framework 함수·wrapper·glossary 씨앗)을 durable 메모리에 저장하고, 002가 예약한 프리픽스 자리에 얹는다. 얹은 뒤에도 프리픽스가 byte-stable이고 노드당 cache_read>0이 유지돼야 한다.

**Why this priority**: 발견된 도메인 사실을 프리픽스로 올려 모든 노드가 0.1×로 싸게 알게 하는 것이 002 캐싱의 실제 활용이다. 다만 라운드마다 자라는 living glossary는 ⑥ 몫이라 여기선 **씨앗 1회**까지만 — 범위를 좁혀 캐시 안정성을 먼저 증명한다.

**Independent Test**: scan-domain으로 glossary 씨앗(도메인·상태코드 항목 다수)을 1회 산출하고, 프로파일을 프리픽스에 승격한 뒤 노드 루프를 돌려, SKILL 프리픽스 해시가 노드 간 동일(byte-stable)하고 세션 JSONL에서 노드당 cache_read>0이 유지됨을 실측한다.

**Acceptance Scenarios**:

1. **Given** Framework 또는 DBMS 소스, **When** scan-domain을 1회 돌리면, **Then** 도메인 주제·상태코드 의미(예: 결제수단 코드·인증구분 코드)·명명규칙·비즈니스 어휘를 glossary 씨앗으로 산출한다(라운드별 성장 없음 = ⑥ 범위 밖).
2. **Given** scan 프로파일이 프리픽스 자리에 승격됨, **When** 노드 의미 루프를 돌리면, **Then** 프리픽스는 실행 내내 고정(라운드 내 재캐시 없음)이고 노드당 cache_read>0이 유지된다(002 관측경로 그대로).
3. **Given** 프로파일 승격 전/후, **When** SKILL 프리픽스 텍스트를 해시하면, **Then** 노드 간 동일하다(가변값 혼입 0).

---

### Edge Cases

- **SKILL 매칭 실패**: 후보 스킬의 식별 단서가 관찰값과 안 맞으면 `matched_skill=null` + `no_match_reason`. 정규식은 지어내지 않고 빈 배열.
- **wrapper 절 있는데 누락**: 프로파일에 wrapper가 있어야 하는데 비면 → wrapper 호출이 framework 드롭으로 사라져 모듈 간 의존관계 손실. 가드가 경고.
- **framework 목록에 자기 함수 혼입**: 프로젝트 자기 함수(code_nodes)를 framework 목록에 넣으면 그 함수 호출이 그래프에서 소멸. 가드가 경고.
- **동명 함수 다수**: 같은 이름 루틴이 여럿이면 호출자와 같은 모듈 후보 우선(C `static` 파일 스코프), 없으면 정렬 첫째.
- **op_token이 변수명 등 오매치**: verify 샘플의 [X] 비율·entity 꼬리표로 감지해 정규식 경계를 좁힌다.
- **잔여 진전 0**: 라운드가 새 해소를 못 내면 즉시 종료(무한 루프 방지).
- **테이블 미해소**: entity가 어떤 DDL 테이블과도 안 맞으면 unresolved→잔여, 끝내 안 되면 로그(조용한 삼킴 금지).

---

## Requirements *(mandatory)*

### Functional Requirements

**발견 (scan) — Claude 메인 루프, 1회, 2모드**

- **FR-001**: 시스템은 scan을 **딱 1회**, 메인 루프에서 실행해야 하며, 네이티브 도구(ls/glob/grep/read)와 결정론 verify CLI만 쓴다(서브에이전트·direct-API·MCP 금지). 레거시의 `submit_scan` 도구 래핑은 쓰지 않는다(네이티브 구조화출력).
- **FR-002**: **scan-structure**(Framework 전용)는 ① 드롭할 프레임워크 런타임 함수 목록(glob 패턴 허용), ② 호출 wrapper(`{wrapper, callee_from ∈ first_arg_string|first_arg_identifier}`), ③ 테이블 접근 패턴(`{call_regex(<op_token>+<entity>), op_mappings[{token, op∈SELECT/INSERT/UPDATE/DELETE}], entity_source}`) + `ddl_transform`을 발견해야 한다.
- **FR-003**: **scan-domain**(Framework·DBMS 공통, DBMS도 1회)은 도메인 주제·상태코드 의미·명명규칙·비즈니스 어휘를 **glossary 씨앗**으로 발견해야 한다. **씨앗 = scan 1회 산출물로 확정되고 이후 불변**(라운드 축적 0). 성장·병합·라운드 승격 갱신 로직은 이 기능에서 만들지 않는다(living glossary는 ⑥). scan-domain의 완료 = "1회 발견 → 프로파일에 넣고 프리픽스로 승격"까지.
- **FR-004**: scan은 관찰한 것만 출력해야 한다 — 모든 심볼·패턴은 도구로 본 것(추측·이름 접두사만으로 결론 금지), `evidence_locations`는 `path:line` 형식 3개 이상.
- **FR-005**: scan은 프레임워크 자기 함수(code_nodes)를 절대 `framework_runtime_functions`에 넣지 않아야 한다(넣으면 그 호출이 그래프에서 소멸).

**자기보정 verify 루프**

- **FR-006**: 시스템은 정규식을 verify **통과 없이 출력·적용하지 않아야** 한다. verify CLI는 매치 건수·R/W 엣지 건수·미해결 건수 + 해소 샘플(entity·op_token·DDL 해소 [O]/[X])을 리포트하고, `(?P<entity>)` 누락·문법오류를 거부한다.
- **FR-007**: verify 엔진은 **실제 링킹에 쓰는 테이블 링킹 엔진과 동일 코드**여야 한다("검증한 정규식 == 적용되는 정규식" 단일 보장 = 환각 차단).
- **FR-008 (루프 종료·발산 방지)**: 메인 루프는 verify 실측(커버리지·이상 매치)을 보고 정규식을 refine→재검증하되, **종료 조건을 명시**한다 — (a) 최대 verify 호출 수 도달, **또는** (b) 직전 시도 대비 해소 개선 없음(no-improvement) → 즉시 중단. 무한 refine(발산) 금지. 중단 시 현재 최선을 확정하고 사유를 로그(조용한 실패 금지). 하드코딩 임계값이 아니라 실측 위 품질 판단이되, 안전 캡이 상한.
- **FR-009**: 결정론 R/W가 못 푼 잔여 케이스는 잔여 루프가 샘플에서 공통 패턴을 발견→verify→누적 적용하고, 라운드별 진전(해소 case_id 집합 변화)을 측정해 순-신규 없으면 종료한다(최대 라운드 캡). 진전·종료 사유를 표면화한다.

**적용 (링킹) — skillkit 결정론, 0 토큰**

- **FR-010 (DDL 테이블 적재 — R/W 링킹 전제)**: 시스템은 `data/ddl`의 DDL(예: `zapamcom_schema.sql`)을 결정론으로 파싱해 현행 스키마의 `TABLE`/`COLUMN`/`SCHEMA` 노드와 `HAS_COLUMN`·`BELONGS_TO`(Table→Schema)·`FK` 엣지를 skill DB에 적재해야 한다(LLM 0). 이는 FR-013의 entity→테이블 해소 대상이자 정답지 대조 정합성의 근거다. 002가 안 실은 부분을 003이 채운다.
- **FR-011**: call 분류는 5순위 결정론이어야 한다 — ① internal(프로젝트 루틴; 동명 다수면 호출자와 같은 모듈 우선, C static) → ② wrapper(scan `call_wrappers`로 첫 인자 추출 후 동일 리졸버로 internal/external 재분류) → ③ stdlib 드롭 → ④ framework 드롭(scan `framework_runtime_functions` glob) → ⑤ external. 결과 = `CALLS` 엣지(internal/external), external은 `:FUNCTION:EXTERNAL`/`:MODULE:EXTERNAL` stub.
- **FR-012 (★판정 기준 선고정 — "원인불명 불일치 0"의 근거)**: scan-structure 산출물(`framework_runtime_functions`·`call_wrappers`·stdlib 목록)은 링킹 판정 **전에** 프로파일로 확정돼야 하며, call 분류의 드롭/external 판정과 R/W 미해소 판정은 **오직 이 확정된 프로파일에만 근거**한다. 즉 "이 호출은 external이라 OK / 드롭이라 OK"의 규칙이 발견 결과로 미리 고정된다 — 불일치가 난 뒤 사후에 설명을 지어내는 것(고무줄 설명)을 금지. 정답지 대조 시 각 차이는 **프로파일의 어느 항목(어느 glob·어느 wrapper·어느 stdlib 엔트리)이 근거인지 명시**돼야 하며, 프로파일로 설명 안 되는 차이는 결함으로 처리한다.
- **FR-013**: 테이블 R/W는 scan `table_access_patterns`를 전 소스에 grep→entity 추출→`ddl_transform`(as_is/camel_to_snake_upper/snake_to_camel + fallback_prefixes)로 **FR-010이 적재한 DDL TABLE 노드에 해소**→`op_token`→표준 op→`READS`/`WRITES`(SELECT=READ, 나머지=WRITE; R/W는 코드가 자동, LLM은 표준 op만)로 정합해야 한다. (예: `mpfmdbio("zpay_ap_rltm_auth_hst_i0002")` → entity `zpay_ap_rltm_auth_hst` + op_token `i` → TABLE `zpay_ap_rltm_auth_hst`에 WRITES.)
- **FR-014 (미해소 테이블 처리 — hidden table)**: entity가 어떤 DDL TABLE에도 해소 안 되면 unresolved→잔여→**로그**(FR-015). 지어내 bare TABLE 노드를 만들지 않는다. (실측 근거: zapamcom R/W 대상 7개 테이블이 전부 `zapamcom_schema.sql`에 정의됨 = hidden table 0. DDL에 없는 코드-only 테이블의 노드 생성·R/W 정합은 **이 기능 범위 밖**(후속 spec) — DDL 있는 것만 P2가 정합.)
- **FR-015**: 드롭·미해결·wrapper 추출 실패는 **집계해 표면화**해야 한다(조용한 실패 금지 — dropped_stdlib/dropped_framework/wrapper_unresolved/unresolved 카운트).

**프로파일 승격 + 캐싱 (002 재사용)**

- **FR-016**: scan 산출(codebase_notes·framework 함수·wrapper·table 패턴·glossary 씨앗)을 durable 메모리에 저장하고, 002가 예약한 프리픽스 자리에 승격해야 한다. codebase_notes는 op 결정 신호(token→표준 op 매핑 1줄)를 반드시 포함한다.
- **FR-017**: 프로파일 승격 후에도 SKILL 프리픽스는 byte-stable(노드 간 해시 동일, 가변값 혼입 0)이고, 프로파일은 실행 내내 고정(라운드 내 재캐시 없음)이어야 한다.

**출력·안전·순수성**

- **FR-018**: 출력(CALLS/READS/WRITES 엣지·external stub·NDJSON 이벤트)은 현행 Neo4j 스키마·NDJSON 형식과 1:1이어야 한다(빈값 미저장, 프론트 무변경).
- **FR-019**: skillkit(verify·링킹)은 LLM을 호출하지 않아야 한다(grep으로 anthropic/openai/api_key/http 0건 재증명). 의미는 Claude, 저장·분류는 CLI.
- **FR-020**: 모든 DB 쓰기·wipe는 throwaway DB(`skill`)에만. 정답지 `neo4j` DB는 읽기전용 대조만. 모델 Sonnet 고정, effort 직접.
- **FR-021**: 모든 scan 지침·프롬프트·예시는 범용이어야 한다(zapamcom 국한 금지; 주문/결제 제네릭 예시, 다중 프레임워크 대등).

### Key Entities

- **ScanProfile**: scan 1회 산출의 durable 형태. `matched_skill`·`confidence`·`evidence`·`evidence_locations` + `framework_runtime_functions`(glob) + `call_wrappers` + `table_access_patterns` + `ddl_transform` + `codebase_notes`(op 신호 포함) + `glossary_seed` + `no_match_reason`.
- **TableAccessPattern**: `{id, call_regex(명명그룹 <op_token>+<entity>), op_mappings, entity_source}`.
- **OpMapping**: `{token(프레임워크 raw 매치), op∈SELECT/INSERT/UPDATE/DELETE}`. R/W는 코드가 자동 파생.
- **CallWrapper**: `{wrapper(함수명, framework 목록에도 포함), callee_from∈first_arg_string|first_arg_identifier}`.
- **DdlTransform**: `{ddl_naming_rule∈as_is|camel_to_snake_upper|snake_to_camel, fallback_prefixes[]}`.
- **GlossarySeed**: 도메인·상태코드·명명규칙·어휘 항목의 씨앗 집합(라운드 성장 없음).
- **VerifyReport**: `{matched_sites, edges, unresolved, samples[{entity, op_token, resolved_table}]}` — 자기보정의 실측 근거.
- **CALLS/READS/WRITES 엣지 + external stub**: 현행 스키마 그대로.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001 (CALLS 정확도 — 내부+외부, 방향 분리)**: scan-structure + call 링킹 후, `CALLS` **전체(정답지 52 = 내부+외부)**를 정답지(DB neo4j)와 **두 방향 따로** 판정한다(내부만 보면 이 spec의 존재 이유 절반 = 모듈 의존관계를 검증 안 하는 것 — US1 Independent Test가 external을 보므로 SC도 external을 봐야 일관).
  - **누락(정답지에 있고 우리엔 없음 = false negative)**: 각 건이 프로파일 규칙(FR-012)으로 설명 안 되면 **실패**. 누락 = "호출을 놓쳐 그래프가 불완전" = 품질 결함이라 더 엄격 — **규칙 밖 누락 0**이 목표. (내부·외부 공통)
  - **과잉(우리엔 있고 정답지엔 없음 = false positive)**: 각 건이 규칙(external 승격/드롭/정답지 특이)으로 설명돼야 한다.
  - **★외부 CALLS = 모듈 의존관계(슬라이스가 실패한 지점)**: wrapper 뒤 외부 모듈 호출(예: `mpfm_dlcall("zapamcom10040", ...)`)의 **wrapper→callee 해소가 정답지 외부호출과 일치**하는지 명시 판정(첫 인자 추출→callee 정합이 틀리면 external stub이 엉뚱한 데 붙음). 호출됐지만 정의 안 된 외부 모듈(zapamcom 7개)에 external stub 생성.
- **SC-002 (R/W 정확도 — 방향 분리, 정확일치 아님)**: `READS`/`WRITES`를 정답지와 두 방향 판정. **누락(정답지가 읽/쓰는 테이블을 우리가 안 함)** 은 각 건이 규칙(패턴 미매치 사유·범위 밖)으로 설명 안 되면 **실패**(그래프가 틀리므로 엄격, 목표 규칙 밖 누락 0). **과잉**은 external/잔여 미해결로 설명. 비-교집합 전부 프로파일로 설명돼 원인불명 0(조용한 삼킴 0). ※ "정답지와 똑같은 숫자"가 아니라 "겹침 + 차이 전건 설명".
- **SC-003 (glossary 씨앗 — 관찰분 누락 0)**: scan-domain이 **관찰한(evidence_locations 있는) 상태코드 계열을 빠짐없이** 씨앗에 산출한다 — 관찰했는데 씨앗에 안 넣으면 **실패**(재현율 기준, "1개 뽑고 통과" 차단). 단 **씨앗의 절대 개수는 판정하지 않는다**(개수 하드코딩 금지 = 코드베이스마다 달라 범용성 FR-021 위반, "N개 뽑고 통과" 게임 차단). 관찰 못 한 것의 완전성은 ⑥(living glossary) 몫이므로 씨앗에 요구하지 않는다(FR-003·FR-004 "관찰한 것만"과 일관 — ⑥ 침범 방지). Framework·DBMS 각 1회.
- **SC-004 (캐싱 유지 — scan 루프 포함)**: 프로파일 승격 후 SKILL 프리픽스 해시가 노드 간 동일(byte-stable)이고, 세션 JSONL에서 노드당 cache_read>0 유지(002 SC 그대로). **추가**: scan 자기보정 루프(verify 다수 호출)가 끝난 뒤 이어지는 노드 루프가 노드당 cache_read>0을 유지한다 — scan 과정이 후속 캐싱을 깨지 않음(002 성과 보전).
- **SC-005 (purity)**: `skillkit/` grep에서 LLM/API/http 호출 0건.
- **SC-006 (안전)**: throwaway 가드 — `NEO4J_DATABASE` 허용목록 밖 전거부, 정답지 `neo4j`는 읽기전용.
- **SC-007 (전속성)**: 출력 NDJSON·Neo4j 스키마가 현행과 1:1(프론트 무변경).

## Assumptions

- **002 뼈대 존재**: skill DB에 code_nodes(FUNCTION 등)·call_sites·구조/참조 엣지가 이미 적재됨 = scan/링킹의 입력.
- **정답지 존재**: DB `neo4j`에 zapamcom framework 분석(레거시 analyzer 산출, 214 노드·CALLS 52·READS 16·WRITES 9)이 있고, 읽기전용 대조 대상이다.
- **테이블(TABLE) 노드 적재 = 003 범위 (확정, 2026-07-03 사용자)**: R/W 링킹은 entity를 DDL TABLE 노드에 해소한다. 002 뼈대는 DDL 파싱을 포함하지 않아 skill DB에 TABLE 노드가 0이므로, **003이 최소 DDL 로더(FR-010)를 포함해** `data/ddl/zapamcom_schema.sql`에서 TABLE/COLUMN/SCHEMA를 적재한다. 근거(실측): 정답지 READS/WRITES가 실제 테이블(`zpay_ap_rltm_auth_hst`·`zngm_comm_cd_dtl`·`zord_acnt` 등)을 가리키고, 그 출처 DDL 파일이 존재한다. R/W 링킹이 이 목록을 소비하므로 003 범위에 자연스럽다.
- **SKILL 라이브러리**: `references/`(또는 신규 scan 스킬 문서)에 프레임워크별 식별 단서·정규식·wrapper·framework 함수 목록이 있으면 차용, 없으면 메인 루프가 직접 작성(둘 다 verify 통과 필수). 이 문서들은 범용(다중 프레임워크)이어야 함.
- **환경**: Windows·Git-Bash·venv python, cp949 stdout→utf-8, 경로 D:/·C:/. 모델 Sonnet 고정.
- **범위 경계**: living glossary 성장(씨앗 이후 불변)·⑥ 의미 풀분석(rules/examples/stereotype·AFFECTS_TABLE)·⑦ 후처리·**DDL 없는 코드-only(hidden) 테이블 노드 생성**은 이 기능 밖. 003은 [DDL 테이블 적재 + scan 2모드 발견 + CALLS/READS/WRITES 링킹(DDL 해소분) + 프로파일 승격]까지.
