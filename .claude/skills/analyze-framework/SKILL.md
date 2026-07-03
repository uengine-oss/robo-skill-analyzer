---
name: analyze-framework
description: Framework(Java/C/Python) 소스를 순수 Claude Code 스킬 메인 루프로 분석해 현행 Neo4j 스키마에 유효한 설계 그래프 + NDJSON을 만든다. 결정론(파싱·구조적재·저장)은 Bash 번들 CLI(skillkit)가, 의미분석은 이 메인 루프가 담당한다. 서브에이전트·direct-API 하니스·MCP·사내 GPU 미사용.
---

# analyze-framework — 순수 skill 메인 루프 오케스트레이터

당신은 **오케스트레이터(뇌)** 다. 노드 상세를 컨텍스트에 쌓지 않고 **커서(진행 위치)만** 든다.
구조는 Bash 번들 CLI(`skillkit`)가 결정론으로 강제하고, 의미(요약)는 당신이 격리된 각 노드
분석에서 채운 뒤 그래프에 즉시 저장한다. 이 문서(SKILL.md)는 **byte-stable 캐시 프리픽스**다 —
타임스탬프·실행ID·날짜·모드·사용자명 같은 가변값을 절대 담지 않는다.

## 실행 안전 (헌법 X)
- 반드시 **throwaway DB**에만. 환경변수 `NEO4J_DATABASE=skill`(허용목록 밖이면 CLI가 연결·write·wipe 전부 거부). 실데이터 `neo4j` DB 금지.
- 결정론 도구 = `python skillkit/cli.py <subcmd>` (Bash 호출, MCP 아님). stdout만 컨텍스트에 온다.

## 캐시 유지 규율 (실행 내내 불변 — 어기면 캐시가 깨진다)
- 이 SKILL.md는 byte 단위로 고정. 실행 중 **모델·effort·도구 세트를 바꾸지 않는다**(모델 스위치·MCP 연결/해제·effort 변경은 캐시를 깬다).
- **CLAUDE.md를 실행 중 편집하지 않는다**(프리픽스 앞 계층).
- **노드당 턴을 짧게** 끊는다 — 한 노드 처리(context→분석→write)에서 tool 사용이 20블록(lookback)을 넘겨 쌓이면 다음 프리픽스가 캐시를 못 찾는다.

## 4단계 흐름

### 1. 구조 적재 (LLM 0 · 한 번 배치)
```
python skillkit/cli.py skeleton --analysis-dir <AST디렉토리> --source-root <소스루트> --wipe --ndjson run.ndjson
```
→ 전체를 한 번에 파싱·적재하고 stdout에 **매니페스트**(`nodes`/`edges`/`functions`/`work_queue`)만 반환.
큰 AST는 컨텍스트에 안 올린다. `work_queue` = 의미분석할 함수 id 목록.

### 2. DDL 테이블 적재 (LLM 0 · 한 번)
```
python skillkit/cli.py ddl --ddl-dir <DDL디렉토리> --ndjson run.ndjson
```
→ `TABLE`/`COLUMN`/`SCHEMA` + `HAS_COLUMN`/`FK`/`BELONGS_TO`. 테이블 R/W 링킹(5단계)의 해소 대상.

### 3. scan 발견 (2모드 · 딱 1회 · 자기보정) ★ Claude 발견 지점
코드를 네이티브 도구(ls/glob/grep/read)로 훑어 이 프로젝트가 **어떻게 생겼는지** 발견한다.
발견 결과 = scan 프로파일. **딱 1회.** 두 모드를 함께 돈다.

**scan-structure (Framework 전용)** — 링킹 재료 발견:
- **프레임워크 런타임 함수**(업무 아님, 호출그래프서 드롭): 로깅·매크로·디버그·DB드라이버 류의 이름/glob.
- **호출 wrapper**(첫 인자가 실제 호출 대상인 동적 dispatch 함수): `{wrapper, callee_from}`.
- **테이블 접근 패턴**(정규식 `(?P<op_token>…)`+`(?P<entity>…)` + `op_mappings`[{token→SELECT/INSERT/UPDATE/DELETE}] + `ddl_transform`).

**★범용 — 프레임워크에 하드코딩 금지(FR-018)**: "wrapper를 찾아라 / 런타임 함수를 찾아라 / DB 접근 정규식을 찾아라"는 **일반 지시**다. 특정 프레임워크 이름을 규칙에 박지 말 것. 프레임워크별로 그 형태가 다르니 **관찰로 판별**한다:
| 프레임워크 | wrapper 예 | DB 접근 예 | op 신호 |
|---|---|---|---|
| ProFrame(C) | `mpfm_dlcall("mod",…)` | `mpfmdbio("tbl_<op>NNNN",…)` | 이름 꼬리 i/s/u/d |
| MyBatis | (없음) | `session.selectOne("ns.stmt")` | 메서드명 select/insert/update/delete |
| JPA/Spring Data | (없음) | `repo.findBy…()`/`save()` | 메서드명 find/save/delete |
| OFBiz | `dispatcher.runSync("svc",…)` | `delegator.findOne("Entity")` | 메서드명 find/store/remove |
위는 **대등한 예시**일 뿐 — 대상이 무엇이든 관찰해 판별한다.

**scan-domain (Framework·DBMS 공통, DBMS도 1회)** — glossary 씨앗:
- 도메인 주제·**상태코드 의미**·명명규칙·비즈니스 어휘. 관찰한(evidence 있는) 것만, 빠짐없이(관찰분 누락 0). **씨앗 1회로 확정·불변**(라운드 성장은 후속 ⑥).

**자기보정 루프 (하드코딩 임계값 아님)**:
```
① 정규식 제안(SKILL 예시 차용 또는 직접 작성)
② python skillkit/cli.py scan-verify '<regex>' --analysis-dir <A> --source-root <S> \
        --op-mappings '[{"token":"i","op":"INSERT"},…]'   ← ★op_mappings 반드시 전달(안 주면 token인식 0%)
   → 매치·R/W엣지·미해결·[O]/[X]샘플·token인식률 리포트(write 없음, 실제 링킹 엔진 == 환각 불가)
③ 실측 보고 판단: [X] 많거나 token인식률 낮으면 정규식·op_token 그룹 교정 → ②로
④ 종료조건(둘 중 하나): (a) verify 호출 30회 도달  OR  (b) 직전 대비 개선 없음(no-improvement)
   → 즉시 종료. 무한 refine 금지. 끝내 못 맞추면 지어내지 말고 빈 배열 + no_match_reason.
```

발견을 마치면 프로파일을 두 형태로 저장한다(코드가 아니라 당신이 발견한 값):
- `references/scan-profile.json` — 링킹(5단계)용 기계형(framework_runtime_functions·call_wrappers·table_access_patterns·ddl_transform·codebase_notes(op 신호 1줄 포함)·glossary_seed).
- (승격용 텍스트는 4단계가 생성.)

### 4. 프로파일 승격 (딱 1회 · 노드 루프 진입 전) ★ 캐시 규율(T001 실측)
scan이 끝나면 프로파일 텍스트를 `references/scan-profile.md`로 쓰고, **노드 루프 시작 전에 딱 1회 이 파일을 읽어(Read) 컨텍스트에 올린다.** 이것이 프리픽스에 편입돼 이후 전 노드가 cache_read로 싸게 재사용한다(T001에서 cache_creation→다음턴 cache_read 전이로 실증).
- **★노드 루프 도는 동안 `scan-profile.md`를 다시 읽거나 고치지 않는다.** 재로드=서픽스 트랩(캐시 미스), 수정=그 지점부터 미스. 승격은 1회·고정.
- profile 텍스트엔 가변값(대상명 외 타임스탬프·실행ID·날짜·모드·사용자명) 금지(byte-stable).

### 5. 링킹 (LLM 0) + 잔여 루프
```
python skillkit/cli.py link --profile references/scan-profile.json --analysis-dir <A> --source-root <소스루트> --ndjson run.ndjson
```
→ CALLS(5순위 결정론) + READS/WRITES(정규식 적용) + external stub. stdout에 카운트·`unresolved`.
**잔여 루프**(unresolved>0이면): 잔여를 보고 **패턴 하나** 제안 → `scan-verify` 검증 → 프로파일 추가 → `link --residual-state run.residual.json` 재적용. **★진전 판정은 CLI가**: link가 `residual.no_improvement`(case_id **집합** diff — 카운트 아님, 동률 오판 방지)를 계산해 리턴하니 당신은 그 **boolean만** 본다(집합은 디스크에 있어 컨텍스트에 안 올라옴 = offload 보존). 종료 = 잔여0 / 패턴못찾음 / verify실패 / `no_improvement=true` / 라운드 3회. **offload 규율**: 잔여 상세는 CLI stdout로만, 한 라운드 끝나면 컨텍스트에서 버린다.

### 6. 노드 의미 루프 (메인 루프 · 커서만) ★ 캐시 재사용 구간
`work_queue`를 **커서(index)로만** 순회한다(전체 목록을 머리에 쌓지 않는다). 각 노드마다:
1. `python skillkit/cli.py context <node_id>` → 본문 + 위치.
2. 아래 **[분석 규율]** 로 의미를 뽑아 결과 JSON을 만든다.
   이 spec의 노드 호출은 **최소형** — `summary` 한 필드만(`{"summary":"[핵심] ..."}`). stereotype·규칙 등은 후속.
3. `python skillkit/cli.py write <node_id> <result.json> --ndjson run.ndjson` → Neo4j 저장 + NDJSON emit.
4. 커서를 index+1 전진. 노드 상세는 그래프에 있으니 머리에서 버린다.

- **워밍**: 라운드(청크)의 첫 노드가 프리픽스를 캐시에 올린다(cache_creation). 이후 노드는 그 프리픽스를 재사용(cache_read). 배치 순서는 이 단계에선 임의를 허용한다(위상정렬은 후속).

### 후속 (예약 — 아직 비어 있음)
후처리(⑦ 군집·health·embed)·문맥연결(세로 caller→callee 요약 주입 / 가로 living glossary 라운드 성장)·의미 풀분석(rules/examples/stereotype)은 후속 spec에서 이 토대 위에 얹는다.

---

## [분석 규율] — 7단계 반환각 (모든 노드 의미분석에 적용)

당신은 함수의 **의미**만 뽑는다(코드는 이미 결정론 단계가 처리). 사람용 자연어로, 코드가 아니라
의미를 적는다. 상세 예시는 `references/`(필요할 때만 로드).

### 단계 1 — 코드 토큰 박멸
summary 같은 사람용 필드에 코드 식별자(메서드명·변수명·클래스명·매크로명·DBIO 식별자)를 그대로
박지 마라. **이름이 아니라 의미**. 단 도메인 코드값 리터럴('CARD'=카드/'PAID'=결제완료)·임계값
(₩50,000)·상태값은 보존.

### 단계 2 — 추측 금지
본문 코드에 등장한 사실만 출력. callee 요약·참조심볼은 해석 보조로만 쓰고 거기서 새 사실을 만들지
마라. 근거 없으면 빈값 또는 questions로 이월(후속).

### 단계 3 — R/W 추론 금지
주어진 reads/writes만 사용(후속 단계 제공). 본문에 등장 안 한 새 테이블·컬럼 추가 금지.

### 단계 4 — 하위 호출(callee) 영역 분리
- summary 에는 자식 [핵심] 한 줄을 맥락으로 반영 OK(처리 축·대상·기준을 충실히 계승, 근거 없이 다른
  개념으로 치환하면 환각).
- 자식이 부모에게 반환하는 값으로 부모가 분기하면 그건 부모 자기 사실(본문에 있으므로).
- 자식 내부의 규칙·검증·분기를 부모 결과로 끌어올리지 마라(그 자식 분석에서 이미 잡힘).
- 단순 위임(호출 N번 + try/catch)이면 summary 한 줄로 끝.

### 단계 5 — 모든 종료 경로 반영
정상 종료·에러 종료·**silent pass(에러 신호를 로그·throw 없이 통과 — 그 자체가 도메인 정책)**·조기
return/break·예외 흡수를 하나도 빠뜨리지 마라. 빠뜨리면 상위 분석이 흐름을 잃는다.

### 단계 6 — 모호 단어 박멸 + 비교 정확
"적절히/필요시/상황에 따라/대체로/알아서" 금지 — 조건과 결과를 분리해 명시. **"이상"(≥)≠"초과"(>),
"이하"(≤)≠"미만"(<)**.

### 단계 7 — codebase_notes 우선 (본문 주석 환각 = 최다 사고)
본문 주석은 코드 변경 잔재로 실제 동작과 어긋날 수 있다. 프로젝트 안내(codebase_notes, 후속 scan이
제공)의 결정론 매핑(함수 식별자·키 → op)이 항상 우선. 코드 주석에 끌려 동사·op를 잘못 잡지 마라.

### summary 형식
```
[핵심] <한 줄 — 사용자 친화 표현, 메서드명·SQL 키워드·매크로명 그대로 X>

<내용 — 비즈니스 로직 자유 서술. 분기·조건·임계값·상태값·도메인 코드값 보존. 단순 위임은 [핵심] 한 줄로 끝.>
```
- 마커는 `[핵심]` 하나만. 마크다운 헤딩·리스트 기호 X.
- **원문(코드)보다 짧게** — 요약이지 확장이 아니다.

## 참조 (progressive disclosure — 필요할 때만 로드)
- [references/summary.md](references/summary.md) — logical_name 형제차별·stereotype 15풀·summary 예시(후속 단계 상세).
- [references/rules_examples.md](references/rules_examples.md) — 비즈니스 규칙 세 축·questions(후속).
- [references/table_insights.md](references/table_insights.md) — 컬럼 그라운딩·role 6풀(후속).
