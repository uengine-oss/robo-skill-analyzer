# Contract: Neo4j 고정 스키마 (현행 재현 — 무변경)

헌법 VIII. 현행 analyzer 스키마를 그대로 재현(프론트·catalog 무변경). (승계: `shared/neo4j/*`)

## 식별·라벨 규칙
- 노드 식별키 = **`id` 하나**(종류 무관). MERGE `{id}`로 dedup.
- 라벨 = **그 노드의 antlr TYPE 단일(UPPER_SNAKE)**. 역할 라벨(FUNCTION/MODULE) 저장 안 함(타입에서 파생). 외부 콜리 stub만 `:FUNCTION:EXTERNAL`/`:MODULE:EXTERNAL`(이 spec 범위 밖 — 링킹).
- **빈값 미저장**: `SET n += {비어있지 않은 키}`(0·False는 유지).
- stereotype 동적 라벨(`SET node:`COMMAND``)은 의미/후처리 단계(후속 spec).

## 이 spec이 만드는 것
- 노드: CodeNode(라벨=antlr type)·Module·Package·Variable·Constant·DataType (의미필드 null).
- 엣지: PARENT_OF·HAS_MEMBER·BELONGS_TO·NEXT·REFERENCES·INIT_BY.
- 속성: `id`·name·file_path·start_line·end_line·return_type·params·notes(comment+annotations join). **signature 미저장**(params/return_type 대체).
- **NEXT는 DBMS 구문 실행흐름 전용** — 이 spec 대상 zapamcom(C, Framework)에선 **미생성 가능**(정상, 검증 시비 아님).

## 이 spec의 "전속성" 계약 (헌법 VIII)
- **구조 속성 = 100% 재현**(위 노드/엣지/속성). **의미·후처리 속성 = null/미생성**(summary·stereotype·logical_name·CALLS·READS/WRITES·EM·health·component_id·embedding·stereotype 동적라벨 = 후속 spec). data-model.md §2b와 동일. "왜 embedding 없냐" 시비는 이 계약으로 종결.

## 제약/인덱스 (ensure_schema, idempotent)
- UNIQUE: SCHEMA/TABLE/COLUMN/PACKAGE/RULE/EXAMPLE/QUESTION의 `id`. (코드노드는 라벨 열린집합이라 제약 없이 id 단일 유니크로 MERGE dedup)
- INDEX: TABLE.schema.
- wipe: `MATCH (n) DETACH DELETE n` — **throwaway DB(`skill`)에만**, 가드로 강제.

## 범위 밖(후속 spec에서 이 스키마 위에 추가)
- CALLS·READS/WRITES·HAS_COLUMN·FK·HAS_RULE/HAS_EXAMPLE/HAS_QUESTION·AFFECTS_TABLE.
- health(risk_level·in_call_cycle)·component_id·embedding.

## 불변식
- 소비자(프론트·catalog)는 `라벨 + node.id`만 읽으면 됨 — 현행과 동일.
