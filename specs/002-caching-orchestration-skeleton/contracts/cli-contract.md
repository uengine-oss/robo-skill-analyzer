# Contract: Bash 번들 CLI (skillkit)

결정론 도구는 **Bash로 부르는 파이썬 번들 CLI**다(MCP 아님). 스킬 메인 루프가 `python skillkit/cli.py <subcmd> ...`로 호출하고 **stdout(JSON/NDJSON)만** 컨텍스트에 온다. 스크립트 코드는 안 온다.

## 공통
- 접속: 환경변수 `NEO4J_URI`/`NEO4J_USER`/`NEO4J_PASSWORD`/`NEO4J_DATABASE`(기본 `skill`). 파이썬 = 레포 `.venv/Scripts/python.exe`.
- **파괴 안전 가드(MUST)**: `NEO4J_DATABASE`가 허용목록(기본 `skill`) 밖이면 **wipe뿐 아니라 모든 write(MERGE/SET/CREATE)와 연결 자체를 거부**하고 비0 종료(단순 wipe만 막으면 실수로 non-skill DB에 write 가능 — 그것까지 차단). 실데이터 `neo4j` DB 완전 보호.
- 오류는 stderr + 비0 종료. silent 빈 결과 금지.

## `skeleton` — 뼈대 적재 (US2)
```
python skillkit/cli.py skeleton \
  --analysis-dir <AST디렉토리> --source-root <소스루트> \
  [--wipe] [--ndjson <run.ndjson>]
```
- 입력: antlr JSON 디렉토리(`data/analysis/zapamcom`) + 소스 루트(본문 슬라이싱용).
- 동작: 전체 **한 번의 배치**로 파싱·적재(파일 실패 격리) → Neo4j 뼈대(의미 null) + 구조 엣지(PARENT_OF·HAS_MEMBER·BELONGS_TO·NEXT·REFERENCES·INIT_BY) + call_sites 수집. `--wipe`는 throwaway DB에만.
- **stdout = Manifest(JSON 한 줄)**: `{nodes, edges, functions, work_queue, files_ok, files_failed, db}`. 큰 AST/JSON은 stdout에 넣지 않는다(MUST).
- `--ndjson` 지정 시 node/relationship/phase 이벤트를 파일로 스트리밍(현행 형식).

## `context` — 노드 컨텍스트 조회 (US3, 읽기 전용)
```
python skillkit/cli.py context <node_id>
```
- stdout = `NodeContext(JSON)`: `{id, label, signature, file_path, start_line, end_line, code_body}`.
- 메인은 이 결과를 **누적하지 않고** 해당 노드 분석에만 쓴다(커서-only).

## `write` — 의미 결과 저장 + emit (US3)
```
python skillkit/cli.py write <node_id> <result.json> [--ndjson <run.ndjson>]
```
- 입력: 메인 루프가 낸 의미 결과 JSON(이 spec은 최소형: `{summary?, ...}`). 스키마 전 필드 품질은 후속 spec.
- 동작: 노드 의미필드 Neo4j SET + NDJSON node/relationship emit(현행 형식). 노드 단위 즉시(배치 누적 X).
- stdout = 저장 요약(JSON): `{node_id, saved: true}`.

## `usage` — 캐싱 실측 집계 (R1, 검증 보조)
```
python skillkit/cli.py usage --otel-log <otel.jsonl> [--session-jsonl <session.jsonl>]
```
- OTEL `api_request` 이벤트(또는 세션 JSONL usage)에서 노드별 `cache_read_input_tokens`/`cache_creation_input_tokens` 추출·집계.
- stdout = `{nodes: [{node_id?, cache_read, cache_creation, input, output}], warmed_node, all_hit: bool}` — SC-002 판정용(워밍 노드 제외 전 노드 cache_read>0이면 all_hit=true).
- ※ 관측 필드명은 구현 초기 실측 게이트(research R1)로 확정 후 고정.

## 계약 불변식
- 모든 서브커맨드는 **stdout에 큰 원문(AST/본문 다건)을 싣지 않는다**(매니페스트·요약·단건 컨텍스트만).
- MCP로 노출하지 않는다(Bash 호출 전용).
- 결정론: 같은 입력 → 같은 그래프(2회 실행 동일, SC 재현성).
