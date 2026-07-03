# 의미분석 — table_insights (테이블별 role + 컬럼 의미)

> 현행 `prompts/framework/code_table_insights.yaml` 원문 이식. reads/writes 있을 때만. [common.md](common.md) 7단계가 상위 규율.

## 출력
```
table_insights: [
  { table: "db.schema.ORDER", role: "WRITE-then-READ",   // role 허용 풀 6개 중
    columns: [ { name:"ORDER_STATUS", logical_name:"주문상태", description:"주문 상태 코드" } ] }
]
```

## 0. 작성 절대 원칙
- **0.1 컬럼 그라운딩** — reads/writes 테이블 컨텍스트의 `컬럼:` 목록 = 그 테이블 실제 컬럼(권위 출처). 본문에서 그 컬럼을 쓰면(직접 SQL뿐 아니라 구조체 멤버 `<table>_<op>_in.<col>`·대입·바인딩으로 등장해도) 빠짐없이 출력. 단 목록에 **없는** 이름은 추측·생성 X. 목록 없으면 본문 직접 등장 컬럼만. 모호하면 questions로 이월.
- **0.2 코드 식별자 X** — 컬럼명 자체는 본문 그대로 보존. description 자연어엔 메서드명·setter·getter 같은 코드 토큰 X.
- **0.3 body 주석 환각 차단** — 컬럼 사용 역할 결정 시 codebase_notes/실제 SQL 위치가 진실. 주석 무시.
- **0.4 빈값 규칙** — reads/writes 모두 비면 `table_insights: []`. 테이블은 있지만 본문 컬럼 등장 0이면 `columns: []`(역할만). 추측 컬럼 절대 X.

## [1] role — 테이블별 1개 분류 (허용 풀 6)
- `READ-only` — SELECT만. 조회 후 분기/응답 조립.
- `WRITE-only` — INSERT/UPDATE/DELETE만. 후속 SELECT 없음.
- `WRITE-then-READ` — 쓰고 같은 트랜잭션에서 다시 SELECT(시퀀스·자동컬럼 회수).
- `append-only` — INSERT만. 갱신·삭제 X(이력/로그).
- `lookup` — SELECT 후 코드/상태값을 결정에 씀(단순 표시 X).
- `upsert` — INSERT-or-UPDATE(MERGE/ON CONFLICT).

**결정 트리**: INSERT만+같은 테이블 UPDATE/DELETE 없음 → append-only / 쓰고 같은 tx에서 SELECT → WRITE-then-READ / MERGE·ON CONFLICT → upsert / SELECT만+분기·계산·매핑 사용 → lookup / SELECT만+그대로 반환 → READ-only / INSERT·UPDATE·DELETE만+후속 SELECT 없음 → WRITE-only.

**안티패턴**: X SELECT+반환만인데 lookup → O READ-only. X INSERT만인데 WRITE-then-READ → O append-only/WRITE-only. X UPDATE 한번인데 upsert → O WRITE-only.

## [2] columns — 테이블별 N개
본문에 직접 등장한 컬럼만. 추측 절대 X.
- **등장 위치**: raw SQL(SELECT/WHERE/SET/VALUES/JOIN ON) · `@Column("...")` · setter/getter · mapper/ORM 인자.
- **각 컬럼 3필드**:
  - `name` — DDL 컬럼명 정확히. 추측 X. 대소문자 본문대로.
  - `logical_name` — 짧은 업무 표시명(2~10자 체언, 예 ORDER_STATUS→"주문상태"). 코드 식별자·DDL 타입·물리명 그대로 X. 문장형 X. 근거 부족하면 빈 문자열.
  - `description` — 비즈니스 의미 한 줄. **4가지 준수**: ① DDL 타입 X(VARCHAR2(20) 적지 X) ② 메서드명 X(getOrderStatus 적지 X) ③ 동어반복 X("주문상태를 저장하는 컬럼" 금지) ④ 추론 불가 → 등장 맥락만 + 모호점은 questions.
- **description 좋은 예**: STATUS → "주문 상태 코드('PAID'=결제완료 / 'CANCEL'=취소 / 'PENDING'=대기)" / ERR_MSG → "고객 노출용 오류 안내 문구(실패 분기에서만 갱신)" / SETTLE_DATE → "정산일자(YYYYMMDD, 마감 처리 후 확정)" / RESPONSE_CODE → "외부 PG 응답 코드('0000'=성공 / '0001'=한도초과)".
- **안티패턴**: X "VARCHAR2(20) 컬럼" → O "주문 상태 코드('PAID'/'CANCEL'/'PENDING')". X "getOrderStatus가 반환하는 값" → O "주문 상태 코드". X "주문 상태를 저장하는 컬럼"(동어반복) → O "주문 상태 코드 — 결제 흐름 분기에 사용". X SQL에 없는 CREATED_AT 추측 → O 본문에 없는 컬럼 출력 X, 의문은 questions.
