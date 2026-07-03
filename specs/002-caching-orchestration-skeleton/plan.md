# Implementation Plan: 캐싱 구조 + 오케스트레이션 뼈대 (순수 skill 메인 루프)

**Branch**: `002-caching-orchestration-skeleton` | **Date**: 2026-07-03 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-caching-orchestration-skeleton/spec.md`

## Summary

순수 Claude Code 스킬의 **메인 루프**가 오케스트레이터가 되어, 결정론 뼈대(antlr JSON → Neo4j 구조 노드/엣지 + 매니페스트)를 **Bash 번들 CLI(파이썬)**로 올리고, 노드 의미분석 루프를 **byte-stable 캐시 프리픽스(SKILL.md 금괴) + 커서-only offload + 라운드 배치 워밍**으로 돌린다. 이 spec의 유일한 완료 관문은 **노드당 `cache_read_input_tokens > 0` 실측**(캐싱 성립) + **byte-stable 프리픽스** + **메인 컨텍스트 커서-only**다. 의미 품질(1콜 스키마)·scan·glossary·위상정렬은 후속 spec이 이 토대 위에 얹는다.

기술 접근: 현행 analyzer(`robo-data-analyzer`)의 검증된 결정론 코드(step2 load_ast + reference_linker + shared/neo4j upsert Cypher + NDJSON graph_stream)를 시드/승계해 Bash CLI로 이식(MCP 아님). 첫 대상 zapamcom은 AST(`data/analysis/zapamcom/*.json`) 재사용. throwaway Neo4j DB `skill`에만 실행.

## Technical Context

**Language/Version**: 결정론 CLI = Python 3.11+ (현행 analyzer 코드 재사용). 파서 = 자바 ANTLR 산출 재사용(이 spec은 기존 `data/analysis/*.json` 재사용, 파서 데몬화 범위 밖). 오케스트레이션 = Claude Code 스킬 메인 루프(SKILL.md).

**Primary Dependencies**: `neo4j` 파이썬 드라이버(Bolt), 표준 라이브러리. LLM = Claude Sonnet(Claude Code 메인 루프, 별도 SDK/키 없음 — 하니스 금지). 프레임워크 없음(FastAPI/LangGraph 등 서버 스택 제거).

**Storage**: Neo4j throwaway DB `skill`(bolt://127.0.0.1:7687, neo4j/an1021402). 실데이터 `neo4j` DB 보호 가드. 매 run wipe는 throwaway에만.

**Testing**: 실제 코퍼스(`data/source/zapamcom` + AST) 실행 검증 — Neo4j 그래프·NDJSON을 현행 계약과 대조. 캐싱은 `cache_read_input_tokens` 실측(관측 경로 = Phase 0 research.md 확정). 결정론 검증: 뼈대 CLI 2회 실행 동일 그래프, 프리픽스 byte 동일(해시 비교).

**Target Platform**: 사용자 로컬 Windows + Claude Code(이 세션). Bash 번들 CLI는 로컬 파이썬(venv).

**Project Type**: Claude Code 스킬(오케스트레이터) + Bash 번들 CLI(결정론 도구). 서버 아님.

**Performance Goals**: 반복분(공통 지침) 캐시 히트 구간 프리픽스 비용 ≈ 0.1×(첫 호출 대비). 뼈대 적재 = 한 번의 배치. 메인 컨텍스트 = 노드 수에 비례 증가 0(커서-only).

**Constraints**: 순수 스킬 메인 루프(서브에이전트·direct-API 하니스 금지). 결정론 = Bash CLI(MCP 금지 — 캐시 프리픽스 오염). 캐시 프리픽스 byte-stable(가변값 0). 모델 Sonnet 고정(스위치 금지). 노드당 턴 짧게(20-block lookback 초과 방지). 출력 = Neo4j 고정 스키마·NDJSON 전속성. throwaway DB only.

**Scale/Scope**: 첫 대상 zapamcom(C 절차형, 소규모 — 노드 수백). 설계는 노드 수만 개까지 커서-only로 확장 가능해야.

**NEEDS CLARIFICATION (→ Phase 0 research.md에서 해소)**:
- (R1) 순수 스킬 메인 루프에서 per-node `cache_read_input_tokens` **관측·기록 경로** 확정(FR-010·SC-002 전제). 후보: Claude Code /cost·세션 usage / OTEL 텔레메트리 / 세션 JSONL transcript usage / hooks 캡처. → 최소 1경로 확정 or 대체 측정 명시.
- (R2) Claude Code가 실제 캐시하는 **프리픽스 조립 순서·SKILL.md 주입 위치**, 그리고 실행 중 CLAUDE.md·툴세트 **불변 보장** 방법(byte-stable 실현).
- (R3) `context: fork` 캐시 상속 여부 / 구독(OAuth)에서 fork·서브에이전트 캐싱 OFF 여부(격리가 필요해질 때의 게이트 — 이 spec은 fork 미사용이 기본).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

헌법 v2.0.0 대비 이 spec의 준수 여부(원칙별):

| 원칙 | 요구 | 이 spec의 준수 | 판정 |
|---|---|---|---|
| I 순수 skill·메인루프 | 의미분석=메인루프, 서브에이전트·하니스 금지 | FR-005 메인루프 명시, 서브에이전트/하니스 금지 | PASS |
| II Bash CLI(MCP 아님) | 결정론=Bash 번들 CLI, MCP 금지 | FR-001 Bash CLI·stdout만·MCP 금지 | PASS |
| III parse 1회 배치 | 대상 전체 한 번 배치·실패격리 | FR-002 배치+격리 | PASS |
| IV 구조=도구·의미=Claude | 구조 결정론 강제 | FR-003 뼈대 결정론 / 의미는 후속(이 spec은 캐싱 측정 최소형) | PASS |
| V 링킹+scan 2모드 | 발견스위치·scan 2모드 | 범위 밖(후속 spec) — 이 spec은 뼈대·캐싱만. 미착수라 위반 아님 | N/A |
| VI 커서만+byte-stable+문맥연결 | 메인=커서, offload, byte-stable, 세로/가로 | FR-006·FR-008 byte-stable·커서·offload. 문맥연결은 프리픽스 자리 예약만(후속) | PASS |
| VII DRY=Bash CLI 공유 | 공통=Bash CLI, MCP 아님 | 결정론 코드 공유 설계(Framework/DBMS 공용 자리) | PASS |
| VIII 출력계약 전속성 | Neo4j 고정 스키마·NDJSON 전속성 | FR-003·FR-009 재현. embedding/health/component는 후속 step(단계적) | PASS |
| IX SDD 절대 | specify→plan→tasks | 본 SDD 흐름 준수 | PASS |
| X 실행 안전 | throwaway DB+동의, 실데이터 보호 | FR-011 throwaway·가드 | PASS |

**게이트 결과**: 위반 0. Complexity Tracking 비움.

**#3 위상정렬 의존 — 명시 결정(기록)**: 이 spec의 라운드 배치 순서는 **임의(arbitrary)**로 확정한다. 캐시 재사용 증명(cache_read>0)은 배치 순서와 무관하며, 위상정렬(CALLS 잎→뿌리 bottom-up)은 링킹(④, Calls 엣지) 결과에 의존한다. 이 spec에서 위상정렬을 요구하면 링킹 spec과 **순환 의존**이 생기므로, 위상정렬은 **후속 spec(착수 4번)**으로 미룬다(FR-007·Out of Scope 반영). 헌법 VI의 "bottom-up 세로연결"은 후속 spec에서 이 토대 위에 얹는 것이며, 본 spec 범위 축소는 헌법 위반이 아니라 **단계적 착수(§20)**다.

## Project Structure

### Documentation (this feature)

```text
specs/002-caching-orchestration-skeleton/
├── plan.md              # This file
├── research.md          # Phase 0 (R1 관측경로·R2 프리픽스·R3 fork 확정)
├── data-model.md        # Phase 1 (뼈대 노드/엣지·매니페스트·커서·usage 기록)
├── quickstart.md        # Phase 1 (실행·검증 시나리오)
├── contracts/           # Phase 1 (CLI 계약·NDJSON 계약·Neo4j 스키마 계약)
└── tasks.md             # Phase 2 (/speckit-tasks — NOT created here)
```

### Source Code (repository root = project/robo-skill-analyzer)

```text
project/robo-skill-analyzer/
├── .claude/skills/analyze-framework/
│   ├── SKILL.md                    # ★ byte-stable 캐시 프리픽스(7단계 금괴 규율 + 오케스트레이션 지시)
│   ├── references/                 # progressive disclosure(금괴 상세 — 필요시 로드)
│   └── (schemas/)                  # 후속 spec의 1콜 구조화출력 스키마 자리(예약)
├── skillkit/                       # ★ Bash 번들 CLI(파이썬) — 결정론 도구 (신규, graphmcp/ 폐기)
│   ├── cli.py                      # 서브커맨드 진입점(skeleton / write / ...) — Bash로 호출, stdout만
│   ├── skeleton.py                 # antlr JSON → Neo4j 뼈대 + 매니페스트 (step2 load_ast 승계)
│   ├── ast_reader.py               # antlr_json_reader 승계(노드/엣지/call_sites)
│   ├── reference_linker.py         # REFERENCES/INIT_BY 결정론 매칭 승계
│   ├── neo4j_store.py              # upsert Cypher + throwaway 가드(DATABASE=skill 아니면 wipe 거부)
│   ├── ndjson.py                   # node/relationship/phase/stream_end 이벤트(현행 형식)
│   └── ids.py / props.py           # fqn·nonempty(빈값 미저장) 승계
├── specs/                          # SDD 산출물
└── (graphmcp/ = 폐기 프로토타입 — 덧대지 않음, 참고만)
```

**Structure Decision**: 스킬은 `.claude/skills/analyze-framework/`(SKILL.md = 프리픽스), 결정론 CLI는 신규 `skillkit/`(파이썬 번들, Bash `python skillkit/cli.py <subcmd>`로 호출). 폐기 프로토타입 `graphmcp/`(MCP 서버·서브에이전트 경로)에 덧대지 않고 새 구조로 재작성한다. 결정론 코드는 현행 analyzer의 검증된 step2/shared 로직을 승계·정제. TODO(SKILL_HOME)(CLI의 최종 집이 이 레포냐 robo-code-parser냐)는 후속 유지.

## Complexity Tracking

> 헌법 위반 없음 — 비움.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| (없음) | — | — |
