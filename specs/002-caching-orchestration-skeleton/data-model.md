# Phase 1 Data Model: 캐싱 구조 + 오케스트레이션 뼈대

이 spec의 데이터 엔티티. 뼈대 노드/엣지는 현행 analyzer 스키마를 **그대로 재현**(프론트 무변경). 신규는 매니페스트·커서·usage 기록.

## 1. 구조 노드 (뼈대 — 의미 필드 null)

antlr JSON → Neo4j 노드. **라벨 = antlr TYPE 단일(UPPER_SNAKE), 식별키 = `id` 하나, 빈값 미저장(SET n += 비어있지 않은 키)**. (승계: `data_models/graph_nodes.py`, `shared/neo4j/nodes/*`)

| 종류 | 라벨 | 식별 `id` | 저장 속성(빈값 제외) | 의미필드(이 spec=null) |
|---|---|---|---|---|
| CodeNode | antlr type(FUNCTION/METHOD/…) | `owner.name`(+`:line` 충돌시) | name·file_path·start_line·end_line·return_type·params·notes(comment+annotations) | summary·stereotype·logical_name(후속) |
| Module | antlr type(FILE/CLASS/…) | fqn | name·file_path·start/end_line·notes | summary·stereotype·logical_name(후속) |
| Package | PACKAGE | 폴더경로 | name | — |
| Variable | antlr type(VARIABLE/FIELD/…) | 고유 | name·file_path·line·var_type·init_value·notes | — |
| Constant | antlr type(DEFINE/CONSTANT_FIELD) | 고유 | name·…·value·var_type·notes | — |
| DataType | antlr type(STRUCT/UNION/ENUM) | 고유 | name·…·notes | — |

- Schema/Table/Column(DDL 파생)은 zapamcom(C, DDL 없음)이라 이 대상에선 미생성. 스키마 계약은 유지(후속 대상 대비).

## 2. 구조 엣지 (뼈대)

antlr 트리·참조에서 결정론 도출. (승계: `graph_edges.py`, `shared/neo4j/edges/*`, `reference_linker.py`)

| 엣지 | 끝점 | 이 spec 생성 | 비고 |
|---|---|---|---|
| PARENT_OF | parent→child(중첩) | O | antlr children 트리 |
| HAS_MEMBER | 그릇→멤버(루틴/데이터) | O | 라벨로 멤버종류 구분 |
| BELONGS_TO | 그릇→Package | O | 폴더 소속 |
| NEXT | 구문→다음구문(DBMS 흐름) | O(DBMS만, zapamcom=C라 미생성) | — |
| REFERENCES | CodeNode→Variable/Constant | O | 본문 식별자 매칭(Pass1/2) |
| INIT_BY | Variable/Constant→출처 | O | initValue 식별자 매칭 |
| CALLS | caller→callee(scope) | **범위 밖(링킹 ④)** | call_sites는 이 spec서 수집만(뼈대), 분류는 후속 |
| READS/WRITES·HAS_COLUMN/FK·HAS_RULE/…·AFFECTS_TABLE | — | 범위 밖(링킹/의미/후처리) | 후속 spec |

- **call_sites**(FUNCTION_CALL: {call_id, caller_id, call_text, file, line})·import_refs는 뼈대 CLI가 수집해 매니페스트/그래프 보조데이터로 둔다(CALLS 분류는 링킹 spec).
- **NEXT는 DBMS 구문 실행흐름 전용** — 이 spec 대상 zapamcom(C, Framework)에선 **미생성 가능**(정상). 검증에서 "NEXT 왜 없냐" 시비 방지.

### 2b. 이 spec의 "전속성(全속성)" 계약 (헌법 VIII 검증 시비 방지)

헌법 VIII는 "전속성 재현"을 요구하나 이 spec은 **뼈대 단계**다. 따라서 이 spec의 전속성 = **구조 속성 100% + 의미/후처리 속성은 null(후속 spec이 채움)**로 명시 계약한다:
- **이 spec이 100% 재현하는 것**: 노드 라벨(antlr TYPE 단일)·`id` 단일키·빈값 미저장 규칙·구조 속성(name·file_path·start/end_line·return_type·params·notes·var_type·init_value·value)·구조 엣지(PARENT_OF·HAS_MEMBER·BELONGS_TO·NEXT[DBMS]·REFERENCES·INIT_BY).
- **이 spec에서 null/미생성(후속에서 채움)**: 의미필드(summary·stereotype·logical_name), CALLS·READS/WRITES 등 링킹 엣지, EM(Rule/Example/Question), health(risk_level·in_call_cycle), component_id, embedding, stereotype 동적 라벨.
- ⇒ "전속성인데 왜 embedding이 없냐"는 검증 시비는 이 계약으로 종결: **구조 속성은 전부, 의미/후처리 속성은 단계적**.

## 3. 매니페스트 (뼈대 CLI → 스킬 메인 루프)

뼈대 CLI가 stdout(JSON 한 줄)으로 반환하는 **유일한 큰 입력**. 큰 AST/JSON은 포함하지 않는다.

```
Manifest {
  nodes: int,                 # 적재 노드 수
  edges: int,                 # 적재 엣지 수
  functions: int,             # 의미분석 대상(work_queue 길이)
  work_queue: [node_id, ...], # 의미분석할 노드 id 목록(라벨=루틴)
  files_ok: int, files_failed: int,   # 파일 실패 격리 집계
  db: "skill"                 # 실행된 throwaway DB(가드 확인용)
}
```

- work_queue = 의미분석 대상(루틴 노드) id만. 상세(본문·관계)는 그래프에 있고 메인은 id만 든다.

## 4. 커서 (메인 루프 상태)

메인 루프가 드는 **최소 진행 상태**. 노드 상세를 담지 않는다(헌법 VI).

```
Cursor {
  round_idx: int,             # 이 spec은 임의 배치(위상정렬 후속) — 라운드=단순 청크
  index: int,                 # work_queue 내 현재 위치
  warmed: bool                # 이 라운드 워밍(첫 노드 캐시 생성) 완료 여부
}
```

- 노드 상세는 `python skillkit/cli.py context <node_id>`(후속 spec) 또는 그래프 조회로만 접근. 메인은 index만 전진.

## 5. 노드 컨텍스트 조회 (읽기 전용, 메인이 안 쌓음)

의미분석 입력. 이 spec은 최소형(캐싱 측정용) — 본문 + 식별. (후속 spec에서 callee 요약·reads/writes·참조심볼로 확장)

```
NodeContext {
  id, label, signature, file_path, start_line, end_line,
  code_body   # 본문 원문 슬라이스(그래프/소스에서, 메인 컨텍스트 누적 X)
}
```

## 6. usage 기록 (캐싱 실측 근거)

프로세스 외부(OTEL `api_request` 이벤트 / 세션 JSONL)에서 per-node 수집. (research R1)

```
NodeUsage {
  node_id,
  input_tokens, output_tokens,
  cache_creation_input_tokens,   # 첫(워밍) 노드 > 0
  cache_read_input_tokens        # 워밍 이후 노드 > 0  ← SC-002 판정
}
```

- 완료판정(SC-002): 워밍 노드 제외 전 노드에서 `cache_read_input_tokens > 0`. 회귀 시 0으로 떨어져 가드.

## 7. 상태 전이 (한 대상 실행 흐름)

```
[뼈대 CLI 1회] → Manifest(work_queue)
   ↓ (메인 = 커서만)
[라운드 배치(임의)] → 첫 노드 워밍(cache_creation>0) → 나머지 노드(cache_read>0)
   ↓ (노드마다)
context 조회 → 의미분석 호출(최소형) → 결과 즉시 Neo4j 저장 + NDJSON emit → 커서 index++
   ↓
[스트림 종료 센티넬]
```

- 저장/emit은 노드 단위 즉시(배치 누적 X). 메인 컨텍스트는 커서/매니페스트만(노드 수 비례 증가 0).
