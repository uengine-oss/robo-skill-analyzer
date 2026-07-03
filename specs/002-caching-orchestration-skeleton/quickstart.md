# Quickstart & Validation: 캐싱 구조 + 오케스트레이션 뼈대

이 spec이 end-to-end로 동작함을 증명하는 실행·검증 가이드. 구현 세부(코드 본문)는 tasks.md/구현 단계. 여기는 "무엇을 돌리고 무엇을 확인하나".

## 전제
- Neo4j 실행 중(bolt://127.0.0.1:7687), throwaway DB `skill` 사용(실데이터 `neo4j` 보호).
- AST 준비: `data/analysis/zapamcom/*.json` 존재(기존 파서 산출 재사용).
- 레포 venv에 `neo4j` 드라이버 설치.
- 모델 Sonnet 고정. 실행 중 `/model`·`/effort`·MCP 연결변경 금지(프리픽스 byte-stable 유지).

## 실행 절차
1. **텔레메트리 켜기(캐싱 실측용, research R1)**:
   ```
   set CLAUDE_CODE_ENABLE_TELEMETRY=1
   set OTEL_LOGS_EXPORTER=console   (또는 파일 exporter)
   ```
2. **뼈대 적재(US2)**:
   ```
   NEO4J_DATABASE=skill python skillkit/cli.py skeleton \
     --analysis-dir <repo>/data/analysis/zapamcom \
     --source-root <repo>/data/source \
     --wipe --ndjson run.ndjson
   ```
   → stdout에 Manifest(`{nodes,edges,functions,work_queue,...,db:"skill"}`)만.
3. **스킬 발동(US1/US3)**: `analyze-framework` 스킬 → 메인 루프가 work_queue를 커서로 돌며 라운드 첫 노드로 캐시 워밍 후 나머지 노드를 최소형 의미분석 → `python skillkit/cli.py write ...`로 노드 단위 저장/emit.

## 검증 (Acceptance 3 + 보조)
- **SC-002 (b, ★핵심)**: OTEL `api_request` 이벤트에서 노드별 cache 토큰 확인 → **워밍 노드 제외 전 노드 `cache_read_input_tokens > 0`**. 보조: `python skillkit/cli.py usage --otel-log otel.jsonl` → `all_hit:true`.
  - (구현 초기 실측 게이트) OTEL이 per-node를 안 주면 세션 JSONL `.usage`로 대체 확인.
- **SC-001 (a, byte-stable)**: SKILL.md 텍스트에 가변값(타임스탬프/실행ID/날짜/모드/사용자명) 0건 확인(grep) + 두 실행 SKILL.md 해시 동일. 최종 입증은 SC-002(cache_read>0).
- **SC-003 (c, 커서만)**: 노드 수를 늘려도 메인 루프 컨텍스트가 노드 수에 비례해 커지지 않음(노드 상세 미누적) — 커서/매니페스트만.
- **SC-004/005 (뼈대)**: Manifest `files_failed`가 있어도 완주 / Neo4j 노드 라벨=단일 antlr type·식별키=id·빈값 속성 0(Cypher 검사).
- **SC-006 (NDJSON)**: run.ndjson의 node_event/relationship_event/stream_end가 현행 프론트 형식과 일치.
- **재현성**: skeleton 2회 실행 → 동일 그래프(결정론).

## 안전
- 모든 실행은 `NEO4J_DATABASE=skill`. CLI 가드가 `skill` 아니면 `--wipe` 거부.
- 현행 analyzer 서비스(5502) 미기동.
