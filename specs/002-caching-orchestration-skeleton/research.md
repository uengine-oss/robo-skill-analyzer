# Phase 0 Research: 캐싱 구조 + 오케스트레이션 뼈대

조사 주체 = claude-code-guide(공식 문서·SDK·GitHub 이슈 기반). 우리 환경: Windows, Claude Code, 모델 Sonnet 고정, 구독(OAuth) 로그인. 각 항목은 **Decision / Rationale / Alternatives / 실측 게이트**로 정리.

---

## R1 (★핵심) — 순수 스킬 메인 루프에서 per-node `cache_read_input_tokens` 관측 경로

**Decision**: **OTEL `api_request` 이벤트를 1차 관측 경로로 확정**한다. `CLAUDE_CODE_ENABLE_TELEMETRY=1` + `OTEL_LOGS_EXPORTER=console`(또는 파일)로 켜면 요청(=노드 분석 턴)마다 `api_request` 이벤트에 `cache_read_input_tokens`/`cache_creation_input_tokens`가 실린다(per-request). 2차(보강) = 세션 트랜스크립트 JSONL(`~/.claude/projects/<proj>/<session>.jsonl`)의 usage 메타.

**Rationale**: 메인 루프는 Claude 자신이라 자기 턴의 usage_metadata를 스스로 못 본다 → 관측은 프로세스 외부(텔레메트리/로그)에서 해야 한다. OTEL은 공식 모니터링 경로이고 `api_request` 이벤트가 **per-request** 단위라 노드당 cache_read를 준다(메트릭 `claude_code.token.usage`는 세션 총합이라 부적합).

**Alternatives 고려**:
- `/cost` 명령: cache_read 포함 여부 문서 미확인(🔴). 수동 UI라 자동 판정에 부적합.
- Hooks(SessionEnd/PreToolUse)에서 usage 캡처: `current_usage` 접근 가능 여부 미확인(🔴).
- 세션 JSONL: usage 포함되나 엔트리 포맷이 버전 내부 규약이라 `cache_read` 필드명 변동 가능(🟡) → 보강용.

**실측 게이트(구현 착수 초기 1회, tasks에 포함)**: OTEL console exporter를 켜고 zapamcom 첫 노드+둘째 노드를 분석 → `api_request` 이벤트에 (첫 노드) `cache_creation > 0`, (둘째부터) `cache_read > 0`이 실제로 찍히는지, 필드명이 위와 같은지 확인. 만약 OTEL이 per-node를 안 주면 세션 JSONL의 `.usage`를 jq로 파싱(대체). 둘 다 안 되면 완료판정을 "프리픽스 byte 동일(SC-001) + 세션 총 cache_read>0"로 강등(정직히 명시).

**우리 설계에의 함의**: FR-010/SC-002(노드당 cache_read>0)는 **OTEL 관측으로 실현 가능**. 실행 절차에 텔레메트리 활성화를 포함한다.

---

## R2 — Claude Code 프리픽스 조립 순서 + SKILL.md 주입 위치 + byte-stable 실현

**Decision**: SKILL.md는 **대화(Layer 3)의 user 메시지로 append**되며 그 앞 프리픽스(Layer 1 system+tools, Layer 2 CLAUDE.md+auto memory)는 불변으로 유지된다. 따라서 byte-stable은 "우리가 SKILL.md 텍스트를 가변값 없이 고정 + 실행 중 앞 계층(도구/모델/effort)을 안 바꿈"으로 달성된다.

**Rationale (공식 문서 확인)**: Claude Code는 프롬프트 캐싱을 **자동 관리**(cache_control 수동 배치 불필요). 프리픽스 = **Layer 1 system+도구정의** → **Layer 2 CLAUDE.md+auto memory+unscoped 규칙** → **Layer 3 대화(user/assistant/tool)**. 공식 문서 명시: *"Plan mode and skill loading append their instructions as conversation messages, so the cached prefix stays intact."* → 스킬 지시가 프리픽스를 안 깬다.

**byte-stable을 깨는 요인(실행 중 회피 규율 = FR-006·FR-012·FR-013)**:
- 도구 세트 변경(MCP 연결/해제) → Layer 1 무효화 ⇒ **스킬 실행 중 MCP 연결/해제 금지**(애초에 결정론은 Bash CLI라 MCP 없음).
- 모델 스위치(`/model`) → 모델별 독립 캐시 ⇒ **Sonnet 고정, 루프 중 스위치 금지**.
- effort 변경(`/effort`) → 별도 캐시 키 ⇒ **effort 고정**.
- system 내 가변값(타임스탬프/세션ID) → byte mismatch. Claude Code system은 세션 시작 고정값(cwd·플랫폼·브랜치)만 담고 런타임 불변 ⇒ **우리는 SKILL.md에 가변값 안 넣기만 하면 됨**.
- CLAUDE.md mid-session 편집 → **적용 안 됨**(효과 없음)이라 캐시엔 무해하나, 세션 시작 시점의 CLAUDE.md가 프리픽스에 포함되므로 실행 전 확정.
- 20-block lookback 초과 / compact → 캐시 미스 ⇒ **노드당 턴 짧게(1~2 메시지)**, compact 회피(offload로 컨텍스트 안 키움).

**Alternatives**: 프리픽스를 우리가 손으로 조립(direct-API) — 헌법 I 위반(하니스). 폐기.

**우리 설계에의 함의**: SC-001의 "byte-stable 검증 대상"은 우리가 넣은 SKILL.md 텍스트 동일성(직접 확인 가능)이고, **실제 캐시 프리픽스 안정성의 최종 입증은 SC-002(cache_read>0)**다(원인-결과). 리뷰 지적 #2와 정합.

---

## R3 — context: fork 캐시 상속 / 구독에서 fork·서브에이전트 캐싱

**Decision**: 이 spec은 **fork/서브에이전트 미사용**(메인 루프 단일). 격리가 필요해지는 후속 상황을 위해 사실만 확정해 둔다: **fork = 부모 캐시 상속(cache_read>0)**, **정규 서브에이전트 = 캐싱 OFF(enablePromptCaching:false 하드코딩, GitHub #29966) + 5분 TTL**.

**Rationale (공식 문서 + 이슈)**: fork는 부모 system·도구·대화 이력을 정확히 상속해 첫 요청이 부모 캐시를 읽는다(`CLAUDE_CODE_FORK_SUBAGENT=1` 또는 Agent 호출 시 `subagent_type` 생략). 정규 서브에이전트는 독립 캐시 + enablePromptCaching:false 버그로 매 요청 uncached → 헌법이 서브에이전트 의미루프를 금지한 근거가 재확인됨(함수당 ~5만 토큰).

**Alternatives**: 서브에이전트로 노드 격리 — 캐싱 OFF라 폐기(헌법 I). 격리가 정말 필요하면 fork(실측 게이트).

**실측 게이트(후속, 이 spec은 불필요)**: 격리를 도입할 때 fork에서 `cache_read>0`이 실제로 찍히는지 + 구독(OAuth)에서 fork 캐싱이 꺼지지 않는지 확인. 안 되면 heavy 작업을 inline+offload로.

---

## 종합 — 이 spec 설계 확정 사항

1. **캐싱은 자동** — 우리는 SKILL.md를 가변값 없이 고정하고, 실행 중 도구/모델/effort를 안 바꾸면 된다(별도 cache_control 코드 없음).
2. **관측은 OTEL** — `CLAUDE_CODE_ENABLE_TELEMETRY=1`로 `api_request` 이벤트의 cache_read를 노드별로 잡는다(실측 게이트로 필드 확인).
3. **격리는 미사용** — fork/서브에이전트 없이 메인 루프 단일. fork는 후속 게이트.
4. 남은 NEEDS CLARIFICATION 없음 — R1~R3 모두 Decision 확정(R1 관측만 구현 초기 실측 게이트 1회 필요).
