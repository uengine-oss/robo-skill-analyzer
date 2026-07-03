<!--
SYNC IMPACT REPORT
- Version change: 1.0.0 → 2.0.0 (MAJOR — 원칙 재정의: 폐기 접근 제거)
- Ratification: 최초 제정 2026-07-02 유지 / Last Amended 2026-07-03
- Source of truth 교체: docs/legacy-analyzer-pure-skill-mcp.html(⛔폐기) → docs/HANDOFF-순수skill-analyzer-2026-07-02.md(결정의 단일 진실)
- 재정의된 원칙(하위호환 불가 = MAJOR):
    - I  순수 skill: "Claude 서브에이전트가 의미분석" → "Claude Code 스킬 메인 루프가 의미분석(캐싱 자동 ON)". 서브에이전트·direct-API 하니스 금지.
    - II 결정론 노출: "파서 = MCP 서버" → "결정론 = Bash 번들 CLI(MCP 금지 — 캐시 프리픽스 오염)". ANTLR 코어 KEEP.
    - VI 컨텍스트: "서브에이전트 격리+요약반환" → "메인=커서만+Neo4j offload + byte-stable 캐시 프리픽스 + 문맥연결 두 축(세로 caller-callee / 가로 glossary)".
    - VII 스킬/DRY: "공통은 MCP 툴 공유" → "공통은 Bash 번들 CLI 공유".
- 강화된 원칙(MINOR 성격, MAJOR에 포함):
    - V  링킹: scan 2모드(scan-structure FW전용 / scan-domain FW+DBMS 공통, DBMS도 1회) 명문화.
    - VIII 출력계약: 전 엣지·전 속성(REFERENCES/INIT_BY/NEXT/health/component/embedding) 100% 재현 명시.
- 신규 섹션: "Additional Constraints"에 1콜 구조화출력 / 모델 Sonnet 고정+effort / ⑤ 0토큰 원칙 추가.
- Deferred TODO: TODO(APPLY_TOOL_SHAPE) → Bash CLI 서브커맨드 형태로 plan 결정. TODO(SKILL_HOME) 유지.
- 의존 템플릿 정합성:
    - .specify/templates/plan-template.md   ✅ 호환(Constitution Check가 본 파일 런타임 참조 — 하드코딩 원칙 없음)
    - .specify/templates/spec-template.md    ✅ 호환
    - .specify/templates/tasks-template.md   ✅ 호환
    - .specify/extensions.yml                ✅ before/after_constitution 훅 없음(무관)
- 후속: 슬라이스 spec 001(001-framework-slice)은 폐기토대(서브에이전트·MCP) 위에 작성됨 → 새 spec이 supersede 예정(본 헌법 개정이 그 전제).
-->

# ROBO Skill Analyzer Constitution

레거시 코드 분석을 **"순수 skill(Claude Code)"** 방식으로 수행하는 프로젝트의 헌법.
결정의 단일 근거 = `docs/HANDOFF-순수skill-analyzer-2026-07-02.md`. 목표는 현행과 byte-동일이
아니라 **"현행 Neo4j 스키마에 유효한 그래프 + 품질 동등"**이다.

**일관성 축(절대 깨지 말 것)**: ① 실행 = 순수 스킬 메인 루프(캐싱 자동 ON, harness·서브에이전트
불사용) ② 결정론 = Bash 번들 CLI(MCP 아님) ③ Claude는 ③scan·⑥analyze 두 지점만, 나머지는 0 토큰
Bash ④ 출력 = 원본 전속성 재현(프론트 무변경).

## Core Principles

### I. 순수 skill — Claude가 뇌, 메인 루프가 실행 주체 (Pure Skill, Main Loop is the Brain)

SKILL.md가 분석의 **주체·오케스트레이터**이며, 의미분석(요약·규칙·역할)은 **Claude Code
스킬의 메인 루프**가 직접 수행한다(MUST). 메인 루프는 프롬프트 캐싱이 자동으로 켜져 있어
SKILL.md(7단계 반환각 금괴 규율)가 **byte-stable 캐시 프리픽스**가 되고, 노드마다 0.1× 가격으로
재사용된다. **의미분석을 서브에이전트에 위임하지 않는다(MUST NOT)** — 서브에이전트는 프롬프트
캐싱이 꺼진 경로라 함수마다 규율을 풀가격 재계산해 함수당 ~5만 토큰이 든다. **별도
direct-API 하니스 프로그램으로 만들지 않는다(MUST NOT)** — 순수성 침해. 노드/서브트리 격리가
정말 필요하면 서브에이전트가 아니라 `context: fork`(부모 캐시 상속)를 쓰되 실측 게이트로
검증한다. 사내 GPU LLM(Qwen)은 기본 미사용(MUST NOT by default) — 의미는 Claude가 담당.
Claude가 토큰을 쓰는 지점은 정확히 둘: **③ scan(1회 발견)**과 **⑥ analyze(노드 의미 루프)**.
나머지 다섯 단계(parse·load_ast·linking·context·post)는 **0 토큰**이다.

근거: 캐싱은 메인 루프에서만 자동으로 켜진다. 순수성(하니스 회피)과 캐싱(서브에이전트 회피)을
동시에 얻는 유일한 형태가 "순수 스킬 메인 루프"다.

### II. 결정론 노출 = Bash 번들 CLI, MCP 아님 (Determinism via Bundled Bash CLI, not MCP)

파싱·링킹·컨텍스트 조립·후처리 같은 결정론 작업은 **Bash로 부르는 번들 CLI로 노출한다(MUST)**.
**MCP 툴로 노출하지 않는다(MUST NOT)** — MCP 툴 정의가 캐시 프리픽스에 얹혀 캐시를 오염시킨다.
Bash로 부르면 스크립트 코드는 컨텍스트에 오르지 않고 **stdout만** 온다. 파싱 엔진은 자바 ANTLR
4.13.2 코어를 재사용한다(KEEP) — Oracle PL/SQL 포함 6언어 정확 파싱은 ANTLR이 최선. **순수
파이썬 ANTLR 재생성 금지(MUST NOT)** — 자바 대비 약 20~30배 느려 사용 불가.

근거: 실행 주체가 Claude Code 메인 루프이고 캐시 프리픽스가 토큰의 기반이므로, 결정론 도구는
프리픽스를 오염시키지 않는 Bash CLI여야 한다.

### III. parse = 한 번 요청, 대상 전체 배치 (One Call, Whole-Target Batch)

한 번의 파싱 실행은 **대상 전체를 단일 JVM 워밍업 재사용으로 처리한다(MUST).** 파일마다
호출/기동을 반복하지 않는다(MUST NOT). 출력은 **완료된 단위부터 NDJSON 스트리밍**하고, **파일
단위 실패는 격리**되며, 배치는 **멀티코어 병렬**로 파싱한다(SHOULD). 큰 AST/JSON은 **Claude
컨텍스트에 올리지 않고** 파서 CLI가 **Neo4j 뼈대에 직접 적재**하며, skill에는
**매니페스트(nodes·edges·work_queue)만** 반환한다(MUST).

근거: 파일당 JVM 기동이 지배 비용이고, 큰 JSON을 컨텍스트에 올리면 폭발한다.

### IV. 구조는 도구, 의미는 Claude (Structure by Tools, Meaning by Claude)

콜그래프·테이블 R/W 등 **구조추출은 결정론 도구가 강제한다(MUST)** — 정적분석이 LLM을 앞선다.
의미분석은 Claude(메인 루프)가 하되 **제공된 구조적 사실에만 근거**하며 없는 관계·규칙을 지어내지
않는다(MUST NOT). 코드에 근거가 없으면 규칙 대신 **질문(Question)**으로 남긴다.

근거: 구조를 LLM에 맡기면 환각·누락·비결정성으로 그래프가 매번 달라진다.

### V. 링킹 = 공통 파이프라인 + 발견 스위치 + scan 2모드 (Linking = Shared Pipeline, Discovery Switch, Two Scan Modes)

링킹은 **발견(scan, 필요할 때만) → 적용(결정론 CLI) → 잔여(scan)** 한 흐름이다. **적용은 언제나
결정론 CLI다(MUST).** 규칙 짜기(발견)만 Claude가 한다.

scan은 **2모드**로 분리한다(MUST):
- **scan-structure** — Framework 전용. 프레임워크 함수·호출 wrapper·숨은 테이블 접근 패턴을 발견해
  링킹 재료(정규식·framework_runtime_functions·call_wrappers)를 만든다.
- **scan-domain** — Framework·DBMS **공통**. 도메인 주제·상태코드·명명규칙·비즈니스 어휘를 발견해
  **living glossary 씨앗**을 심는다. **DBMS도 scan-domain을 1회 돈다(MUST)** — 구조 발견은 불필요하나
  도메인·어휘는 SQL 구문에 안 드러나므로 glossary 씨앗이 필요하다.

전략별: **DBMS = 구조 발견 OFF(자기줄 AST 걷기) · scan-domain ON**, **Framework = 구조 발견 ON
· scan-domain ON**. scan은 정규식/패턴을 제안하고 **결정론 verify 도구로 실제 소스에 돌려 실측한 뒤
Claude가 스스로 판단해 refine하는 자기보정 루프**다(하드코딩 임계값 아님, 잔여 루프 포함).

TODO(APPLY_TOOL_SHAPE): 적용 CLI를 generic 1개로 둘지 구조/정규식 2개로 둘지는 plan 결정.

근거: DBMS와 Framework의 유일한 차이는 "구조 발견 유무"뿐이며 적용은 공통이다. 도메인 지식은
양 전략 모두에 가치가 있어 scan-domain은 공통이다.

### VI. 컨텍스트 안 터짐 + byte-stable 캐시 프리픽스 (Context Never Explodes, Byte-Stable Prefix)

메인은 **노드 상세를 들지 않고 커서(진행 위치)만** 들며, 상세는 Neo4j(외부 메모리)로 offload한다
(MUST). 캐시 프리픽스(SKILL.md 금괴 + scan 전역 프로파일 + glossary)는 **byte 단위로 안정적이어야
하며(MUST)**, 타임스탬프·실행 ID·날짜·모드·사용자명 등 **가변값을 절대 넣지 않는다(MUST NOT)** —
한 글자만 달라도 그 지점부터 캐시가 전부 미스된다. 실행 중 툴 세트 변경·모델 스위치도 캐시를
깨므로 금지한다.

**문맥 연결은 두 축이다(MUST 구분):**
- **세로 = 상위-하위(caller-callee · CALLS 기반)** — bottom-up 위상순서(잎/callee 먼저 → 뿌리/caller)로
  돌며, 이미 끝난 하위(callee)의 **요약 한 줄만** 그래프에서 상위(caller) 분석에 주입한다(본문 전체
  아님). ※ PARENT_OF(중첩)는 CALLS와 다른 관계이며 compacted body가 처리한다(별도 축).
- **가로 = call 무관 living glossary** — 호출관계가 없어도 공유되는 창발 도메인 지식. Claude는 ⑥
  구조화출력에 발견 사실을 **emit만** 하고 쌓거나 정리하지 않는다. **결정론 코드가 라운드 경계에서
  dedup·압축 병합**해 다음 라운드부터 캐시 프리픽스로 **승격**한다. glossary는 **라운드 내내 고정**
  (캐시 히트 보존)하고 **라운드 경계에서만 계단식 상승** = **의도된 라운드당 1회 재캐시**(1.25~2×,
  정상). 라운드 내부는 프리픽스 고정이라 계속 히트한다.

근거: 요약 한 줄도 수만 번이면 메인이 터진다 — 상세는 외부 메모리로. 프리픽스가 조금이라도
흔들리면 캐시가 무너져 토큰 최적화 전체가 무의미해진다.

### VII. DRY — 공통 로직은 Bash 번들 CLI로 공유 (Shared Logic as Bundled CLI, not Duplicated, not MCP)

공통 로직(파싱·구조추출·컨텍스트 조립·Neo4j 저장·NDJSON)은 **복붙하지 않고 Bash 번들 CLI로 빼서**
양 전략(Framework·DBMS)이 호출한다(MUST NOT duplicate). **MCP 툴 공유가 아니다(원칙 II).** 한 번의
실행은 **한 전략으로만** 돌며 섞이지 않는다.

TODO(SKILL_HOME): 결정론 CLI의 물리적 집(이 레포 vs robo-code-parser 분리)은 후속 결정.

근거: 90%가 공통이므로 로직을 통째 복제하면 이중관리·드리프트가 난다. MCP는 캐시 프리픽스를
오염시키므로 공유 수단이 될 수 없다.

### VIII. 출력 계약 보존 — 전속성 재현, 프론트 무변경 (Downstream Contracts Preserved, All Attributes)

**Neo4j 고정 스키마**(노드 라벨 = antlr TYPE UPPER_SNAKE 단일, 단일 `id` 키, 빈값 미저장)와
**전 엣지·전 속성**(CALLS·PARENT_OF·HAS_MEMBER·BELONGS_TO·REFERENCES·INIT_BY·READS·WRITES·NEXT·
HAS_COLUMN·FK·HAS_RULE·HAS_EXAMPLE·HAS_QUESTION·AFFECTS_TABLE + health의 risk_level/in_call_cycle ·
component_id · embedding 등)과 **NDJSON 이벤트 포맷**을 현행과 안정적으로 유지한다(MUST). byte-동일은
**결정론 파서 단계에만** 해당하고, 의미분석은 모델 상이로 **품질 동등**이 목표다. 계약을 바꿀 때는
영향받는 소비자(프론트·catalog)를 반드시 플래그한다(MUST).

근거: 소비자(프론트·catalog)를 깨지 않고 뇌만 교체하는 게 이 전환의 전제다.

### IX. SDD 절대 · 바이브 금지 (Spec-Driven, No Vibe Coding)

모든 작업은 **specify → clarify → plan → tasks → implement → analyze** 순서를 따른다(MUST). 스펙
문서 변경도 **SpecKit 스킬로만** 수행한다(MUST). 즉흥·반응형 패치는 금지한다(MUST NOT).

근거: 드리프트와 미문서화 결정을 예방한다.

### X. 실행 · 파괴 안전 (Safe Execution)

analyzer 계열 executor의 Neo4j wipe(`MATCH(n) DETACH DELETE n`)는 실데이터 삭제 위험이 있으므로,
실제 실행은 반드시 **throwaway DB(예: `skill`) + 명시적 동의**로 한다(MUST). 실데이터 `neo4j` DB는
보호 가드 필수. 현행 analyzer 서비스(포트 5502)는 대체 대상이라 띄우지 않는다. "됐다/동작한다"는
**실제 실행 검증 후에만** 단정하고, 미검증은 미검증이라 명시한다.

근거: 사용자 Neo4j에 실데이터가 있어 무심코 돌리면 삭제된다.

## Additional Constraints & Deferred Decisions

**기술 스택 경계**
- 파싱 엔진: 자바 ANTLR 4.13.2(재사용, Bash 번들 CLI). 오케스트레이션 = Claude Code 스킬 메인 루프.
  구조추출·링킹·컨텍스트·후처리 = Bash 번들 CLI(0 토큰). 의미 = Claude 메인 루프(scan·analyze만).
- 출력 계약: Neo4j 고정 스키마 · NDJSON 이벤트 (현행 유지, 전속성).
- 첫 검증 슬라이스 = **Framework**(대상 예 = `data/source/zapamcom`).

**의미분석 형태**
- 의미분석은 3분할이 아니라 strict **1콜 구조화출력**으로 한다 — summary·stereotype·logical_name·
  table_insights·columns·rules·given/when/then·questions를 누락·타입오류 0으로. 단 구조화출력은 형태만
  보장하므로 **값의 진실은 7단계 금괴 규율을 캐시 프리픽스에 병행**한다. 큰 스키마가 컴파일 한계로
  400(too large)을 내면 **2콜 분할 fallback**을 둔다.
- codebase_insights(가로 glossary emit) 필드를 구조화출력에 포함한다 — Claude는 emit만, 병합은 코드.

**모델 · 씽킹**
- 모델은 **Sonnet 하나로 고정**한다(한 세션 한 모델 — 모델 스위치가 캐시를 깬다). 노드별 모델
  라우팅은 포기하고 **effort(low/medium) + adaptive thinking**으로 대체한다. 구식 `budget_tokens`는
  최신 모델에서 400 에러라 폐기한다.

**단계별 토큰 규율**
- ⑤ 컨텍스트 조립은 **순수 0 토큰(Bash CLI)**이다. 예외는 큰 노드의 one_liner 사전압축 하나뿐이며,
  이는 **토큰 임계 초과 시에만** 도는 god-function 예외로 기본 경로는 0 토큰을 유지한다.

**결정 유보**
- TODO(APPLY_TOOL_SHAPE) — 원칙 V (Bash CLI 서브커맨드 형태로 plan 결정).
- TODO(SKILL_HOME) — 원칙 VII.

## Development Workflow & Quality Gates

- **SDD 흐름**: 원칙 IX에 따라 SpecKit 스킬(specify/clarify/plan/tasks/implement/analyze)로만 진행.
  스킬 미surface 시 `.specify/scripts`+`templates` 직접 수동 실행(결과 동일).
- **Constitution Check 게이트**: plan 단계에서 본 헌법 대비 위반을 점검하고, 위반 시 Complexity
  Tracking에 정당화하거나 재설계한다. 특히 서브에이전트 의미루프·파서/공통로직 MCP 노출·가변값
  프리픽스 혼입·모델 스위치는 헌법 위반이다.
- **캐싱 실측 게이트**: 캐싱 구조를 짠 뒤 노드마다 `cache_read_input_tokens > 0`이 실제로 찍히는지를
  완료 기준으로 삼는다(SHOULD). 안 찍히면 프리픽스에 가변값이 샌 것이며 이후 최적화가 무의미하다.
  fork를 쓸 경우 fork에서도 cache_read가 찍히는지 별도 확인한다.
- **검증 방식**: 실행은 실제 코퍼스(`data/source/*`)로 돌려 Neo4j 그래프·NDJSON을 현행 계약과
  대조한다(원칙 X 안전 조건 하). "됐다"는 실행 검증 후에만.

## Governance

- 본 헌법은 프로젝트의 다른 모든 관행에 **우선**한다.
- **개정 절차**: 변경은 문서화 + 시맨틱 버전 증가 + 의존 템플릿 동기화를 수반한다.
  - MAJOR: 원칙·거버넌스의 하위호환 불가 제거/재정의.
  - MINOR: 원칙/섹션 신규 추가 또는 실질적 확장.
  - PATCH: 문구·오타·비의미적 정정.
- **준수 검토**: 매 SpecKit 게이트(plan의 Constitution Check, analyze 교차검증)에서 헌법 준수를 확인한다.
- 결정의 단일 진실은 `docs/HANDOFF-순수skill-analyzer-2026-07-02.md`이며, 어떤 문서든 이와 충돌하면
  핸드오프가 이긴다.

**Version**: 2.0.0 | **Ratified**: 2026-07-02 | **Last Amended**: 2026-07-03
