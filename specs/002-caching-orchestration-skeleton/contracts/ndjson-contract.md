# Contract: NDJSON 이벤트 (현행 프론트 계약 재현 — 무변경)

뼈대 CLI·write가 방출하는 NDJSON은 현행 analyzer 형식과 **1:1 일치**해야 한다(프론트 무변경, 헌법 VIII). (승계: `shared/log/ndjson_stream.py`, `shared/workflow/graph_stream.py`)

## 이벤트 타입
| type | 필드 | 언제 |
|---|---|---|
| `phase_event` | `{type, event:start|node_done|complete|stopped, node?, run_id?}` | step 시작/완료 |
| `node_event` | `{type, op:"merge", label, labels:[type, stereotype?], id, props}` | 노드 생성/갱신 |
| `relationship_event` | `{type, op:"merge", rel_type, from:{id}, to:{id}, props?}` | 엣지 생성/갱신 |
| `processing_event` | `{type, ...}` | 처리 단위 진행(선택) |
| `stream_end` | `{type:"stream_end"}` | 종료 센티넬(consumer break) |

## 이 spec의 방출
- 뼈대 단계: 구조 노드(`node_event`) + 구조 엣지(`relationship_event`, PARENT_OF/HAS_MEMBER/BELONGS_TO/NEXT/REFERENCES/INIT_BY) + `phase_event`.
- 의미 단계: 노드 의미필드 갱신 `node_event`(props에 summary 등) — 이 spec은 최소형.
- `props`는 표시용 속성만(name·logical_name·signature·summary·stereotype·start_line·dtype 등). 큰 원문 금지.

## 불변식
- 필드명·구조가 현행과 동일(프론트 switch 1:1). `node_event.label`=단일 antlr type, `labels`=[type, stereotype?].
- 종료는 반드시 `stream_end`(안 보내면 consumer hang).
