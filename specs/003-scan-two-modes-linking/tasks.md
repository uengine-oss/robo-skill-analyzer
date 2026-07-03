# Tasks: scan 2모드 + 결정론 링킹

**Input**: `specs/003-scan-two-modes-linking/` (spec.md · plan.md)

**Tests**: 이 프로젝트의 "검증"은 단위테스트가 아니라 **실측 대조**(정답지 양방향 차집합 + 세션 JSONL cache_read + purity grep). 헌법 X·개발워크플로 준수 — "됐다"는 실측 후에만.

**Organization**: plan Structure Decision의 빌드 순서 + 사용자 지정 순서. **T001(프로파일 승격 spike)이 GATE** — 통과 전 캐싱 의존 구현(link/scan 승격) 금지. 각 태스크에 [US]·[P] 표기.

## Format: `[ID] [P?] [Story] Description`
- **[P]**: 다른 파일·의존 없음 = 병렬 가능.
- **[Story]**: US1(CALLS)·US2(R/W+자기보정)·US3(scan-domain+승격)·SC(성공기준 실측).

---

## Phase 1: ★GATE — 프로파일 승격 실측 spike (최우선, 002 T001 방식)

**Purpose**: 003의 최대 리스크 = "동적 발견 프로파일이 실제로 캐시 프리픽스가 되나". 002는 SKILL.md 자체가 프리픽스였으나 003은 프로파일을 **얹어야** 한다. 이게 안 되면 SC-004(캐싱 보전)가 통째로 무너지므로 **먼저 깬다.**

**⚠️ GATE**: T001 통과(판정 기준 충족) 전에는 T010(link)·T014(승격) 구현 금지. 결과로 승격 방식 (a)/(b) 확정.

- [ ] **T001** [US3][SC-004] **프로파일 승격 spike** — `specs/003-scan-two-modes-linking/spike-profile-prefix.md`에 결과 기록.
  - **검증할 두 후보**:
    - **(a) references 파일 참조**: 손으로 쓴 샘플 프로파일을 `.claude/skills/analyze-framework/references/scan-profile.md`에 두고 SKILL.md가 참조 → Claude Code가 이걸 **프리픽스에 캐시하나?** (되면 SKILL.md 프리픽스 메커니즘 그대로 재사용 = 가장 깨끗.)
    - **(b) 메인 루프 고정 블록 캐리**: 메인 루프가 프로파일 텍스트를 노드마다 [SKILL 뒤·서픽스 앞] 고정 블록으로 주입.
  - **★함정 확인(사용자 지적)**: 002에서 references는 "필요시 로드(progressive disclosure)"였다 — 그럼 **매번 로드되면 프리픽스가 아니라 서픽스**일 수 있다. references가 프리픽스로 **한 번 고정 캐시**되는지 vs 노드마다 재로드되는지를 세션 JSONL로 실측 구분.
  - **판정 기준(둘 다 충족해야 (a) 채택)**: ① 승격 후 노드당 `cache_read_input_tokens > 0` **AND** ② 프로파일 텍스트가 **프리픽스 해시에 포함**되고 노드 간 동일(가변값 0). 둘 중 하나라도 실패 → **(b) 재실측**.
  - **★세 번째 갈래 — (a)/(b) 둘 다 cache_read>0 실패 시**: 프로파일을 프리픽스에 얹는 것 **자체가 캐싱과 상충**한다는 발견이다(002 T001은 관측경로라 폴백 여럿이었지만 003 T001은 "프로파일이 캐시되나"라 되거나/안 되거나). 이때 **조용히 (b)로 밀지 말고 사용자에게 표면화 + 003 범위 재협의**: (대안 ⓐ) 프로파일을 작게 압축해 서픽스 허용 / (대안 ⓑ) 프로파일 없이 링킹만 하고 scan 지식은 다른 방식 주입. **"안 되는 게 발견"임을 명시**(설계 되돌림 신호 — implement 첫 보고에 그대로).
  - **방법**: 샘플 프로파일(정적) + 3~5노드 미니 루프 → `python skillkit/cli.py usage`로 노드별 cache_read 집계(002 관측경로 재사용). (a) 실패 시 (b), (b)도 실패 시 세 번째 갈래.
  - **산출**: 채택 방식(a/b/실패) + 근거 수치 + T014 승격 구현 지침(또는 범위 재협의 안).

**Checkpoint**: 승격 방식 확정 → 이후 링킹/scan 구현이 캐싱 위에 안전히 얹힘.

---

## Phase 2: Setup (결정론 재료)

- [ ] **T002** [P] venv에 **sqlglot 설치**(`.venv/Scripts/python.exe -m pip install sqlglot`) + `requirements.txt`(로컬, 미커밋) 기록. FR-010 DDL 파서 의존.
- [ ] **T003** [P] `skillkit/stdlib/{c,java,python}_stdlib.json` 이식(원본 `robo-data-analyzer/shared/lang/stdlib/`) — call 분류 stdlib 드롭 목록.

---

## Phase 3: 결정론 코어 (Foundational — link/verify가 공유) 🎯

**Purpose**: plan #1(단일 엔진)·#3(DDL). 모든 링킹의 결정론 뼈대. LLM 0.

- [ ] **T004** [P][US2] **`skillkit/ddl.py`** — `parse_ddl_file(path, db, default_schema, dialect)` 이식(원본 `shared/ddl/parser.py`, sqlglot). → `TABLE`/`COLUMN`/`SCHEMA` 노드 + `HAS_COLUMN`·`FK`·`BELONGS_TO`(Table→Schema). Oracle 정규화(VARCHAR2·TABLESPACE·`/`)·COMMENT ON 정규식 포함. TABLE id=`fqn(db,schema,name)`. **T005/002 스키마 비충돌 확인**(TABLE id ≠ FUNCTION id 3단계 — plan #3).
- [ ] **T005** [US2] **`skillkit/regex_link.py` — ★단일 링킹 코어(FR-007)**. `link(patterns, ddl_transform, code_nodes, tables, source_root, restrict_to_files) -> LinkOutcome(edges, unresolved, samples, matched_sites, token_recognized)` 이식(원본 `regex_table_linker.py`: 파일 1회 read→finditer→entity→`_resolve_table`(ddl_transform+fallback)→op_token→R/W, unresolved 수집, **FR-013**·**FR-014** 미해소는 지어내지 않고 unresolved로). + `verify_report(...)`(같은 코어 호출, **write 없음**, 매치·엣지·미해결·해소샘플 [O]/[X] 리포트). **write는 이 모듈에 없음** — 저장은 T010 link이 별도.
- [ ] **T006** [P][US1] **`skillkit/call_classify.py`** — `classify_call_sites(call_sites, code_nodes, framework_names, wrappers) -> CallClassifyResult(edges, dropped_stdlib, dropped_framework, wrapper_unresolved)` 이식(원본 `call_classifier.py` 5순위, **FR-011**: internal→wrapper(첫인자 추출 재분류)→stdlib드롭→framework드롭(glob)→external). → `CALLS`(internal/external). **★call분류엔 verify 루프 없음(비대칭, plan #1·사용자 조임#1)**: R/W는 정규식이 불확실→scan-verify 자기보정 / **call분류는 프로파일(framework glob·wrapper 목록)이 곧 판정근거→refine할 게 없음.** call분류의 "검증"=**FR-012(판정 기준 선고정) + 대조 스크립트 근거요구(T017)**로 대체. 이 비대칭을 모듈 docstring에 명시(오해 차단).
- [ ] **T007** [P][US3] **`skillkit/scan_profile.py`** — ScanProfile load/save(durable JSON) + 검증 가드(framework 목록에 자기함수 혼입 경고 / wrapper 절 있는데 빈배열 경고 = FR-005·엣지케이스) + **승격 텍스트 생성**(T001 채택 방식 (a)/(b)에 맞춰; codebase_notes op 신호 1줄 포함 FR-013).

**Checkpoint**: 결정론 코어 완성 — CLI가 이걸 감싸면 링킹 동작.

---

## Phase 4: CLI 서브커맨드 (링킹 적용)

**Purpose**: plan Structure Decision — `ddl`·`scan-verify`·`link` 3개. utf-8 reconfigure·throwaway 가드 계승(002).

- [ ] **T008** [US2] `cli.py`에 **`ddl`** 서브커맨드 — `--ddl-dir --db` → T004 파싱→ Neo4j 적재 + NDJSON emit(HAS_COLUMN/FK/BELONGS_TO). throwaway 가드.
- [ ] **T009** [US2] `cli.py`에 **`scan-verify <call_regex>`** — T005 `verify_report` 호출 → 리포트 stdout(**write 없음, dry-run**). `(?P<entity>)` 누락=`MISSING_GROUP`, 문법오류=`INVALID_REGEX` 거부(FR-006). 자기보정 루프가 이걸 반복 호출.
- [ ] **T010** [US1][US2] `cli.py`에 **`link --profile <json>`** — 프로파일 로드 → **T006 call 분류(CALLS) + T005 R/W(READS/WRITES)** 둘 다 실행 → Neo4j write + NDJSON emit. external stub `:FUNCTION:EXTERNAL`/`:MODULE:EXTERNAL`. 드롭·미해결·wrapper_unresolved **집계 표면화**(FR-015). ★T001 GATE 통과 후 구현.

**Checkpoint**: `ddl`→`link`으로 CALLS·READS·WRITES가 그래프에 실림(scan 프로파일 주어지면).

---

## Phase 5: scan 오케스트레이션 (Claude 메인 루프 — SKILL.md)

**Purpose**: FR-001~005·013. 발견 = 메인 루프 1회 2모드, 자기보정. **byte-stable 유지**(SKILL 지시는 정적, 프로파일은 T001 방식으로 별도 승격).

- [ ] **T011** [US1][US2] `SKILL.md`에 **scan-structure 절** 추가(2모드 중 구조, FR-001·FR-002) — 네이티브 도구(ls/glob/grep/read)로 framework 함수·wrapper·테이블 패턴 발견 지시. **자기보정 루프**: 정규식 제안→`scan-verify`(T009)→실측 보고 refine→충분까지. **종료조건 명시**(FR-008): 최대 verify 호출수 **또는** no-improvement→중단, 사유 로그. submit_scan 안 씀(네이티브 구조화출력). **★발견 규율(FR-004·FR-005)**: 모든 심볼·패턴은 **도구로 본 것만**(추측·이름 접두사만으로 결론 금지), `evidence_locations` **≥3**(`path:line`), 프레임워크 자기함수를 `framework_runtime_functions`에 넣지 않음(T007 가드와 이중).
- [ ] **T012** [P][US3] `SKILL.md`에 **scan-domain 절** — 도메인·상태코드·명명규칙·어휘 → **glossary 씨앗(관찰분 빠짐없이, 개수 판정 안 함 = SC-003)**. Framework·DBMS 공통(DBMS도 1회). **씨앗 이후 불변**(라운드 성장 = ⑥, FR-003).
- [ ] **T013** [P][US1][US2] `references/` 갱신 — scan 프롬프트·정규식·wrapper 예시를 **범용(다중 프레임워크 ProFrame·MyBatis·JPA·OFBiz 대등, 주문/결제 제네릭)**으로(**FR-021**). zapamcom 국한 잔재 제거.
- [ ] **T014** [US3] **프로파일 승격 구현** — T001 채택 방식((a) references or (b) 고정블록)으로 scan 산출을 프리픽스에 **1회, scan 종료 후 노드 루프 전** 승격(**FR-016**·**FR-017**). **노드 루프 중 수정 금지**. `scan_profile.py`(T007) 연동.

**Checkpoint**: 스킬 invoke → scan(2모드·자기보정) → 프로파일 → `link` 자율 흐름 성립.

---

## Phase 6: 잔여 루프 (US2 — purity 경계 최위험 지점)

**Purpose**: FR-009. 결정론 R/W가 못 푼 잔여를 메인 루프가 패턴 발견→verify→누적 적용. ★**레거시 서브에이전트(`run_structured_agent`)를 메인 루프로 전환**(헌법 I) — 여기가 토큰 새는 유일한 새 지점이라 **offload 규율 필수**(사용자 조임#3).

- [ ] **T015** [US2] **잔여 진전 측정 CLI 헬퍼** — `link`(T010) 결과에 unresolved case_id 포함. 라운드 간 **case_id 집합 diff(resolved=prev−next, new=next−prev)**로 진전 측정(카운트 아님, 원문 계승). baseline(결정론 패턴만) 대비 순-신규 엣지 산출. no-improvement(집합 변화 0) 판정을 CLI가 계산.
- [ ] **T016** [US2] `SKILL.md`에 **잔여 루프 절** — 메인 루프 오케스트레이션: {잔여 샘플(~30) 보고 패턴 하나 제안 → `scan-verify`→실패시 종료 → `link` 재적용 → T015로 진전 확인}. 종료: 잔여0/패턴못찾음/verify실패/진전0/MAX라운드(ENV, 기본 3). **★offload 규율(조임#3)**: 잔여 샘플은 **CLI가 파일/stdout로** 주고, 메인은 "이번 라운드 패턴 하나" 제안 후 **결과를 CLI에 넘기고 컨텍스트 비움**(라운드 누적이 20-block 안 밀게). 못 푼 잔여 = 정직하게 미해결 반환(FR-009·FR-015 조용한 삼킴 금지).

**Checkpoint**: 잔여까지 R/W 커버리지 최대화, 캐싱 안 깸.

---

## Phase 7: 대조·실측 검증 (성공기준 — SC)

**Purpose**: SC-001~007. "됐다"는 여기 실측 후에만.

- [ ] **T017** [SC-001][SC-002] **`tools/compare_ground_truth.py` --edge 확장** — CALLS(**내부+외부**)·READS·WRITES를 (from,to) 양방향 차집합(교집합/누락/과잉). ★**각 차이의 프로파일 근거 출력**(어느 framework glob·wrapper·stdlib 엔트리·미해결 case가 근거) → **FR-012 강제**(근거 없는 차이=결함). 외부 CALLS는 wrapper→callee 해소가 정답지 외부호출과 일치하는지.
- [ ] **T018** [SC-001][US1] **CALLS 실측** — zapamcom `ddl`→scan→`link` 후 T017로 대조. **누락(정답지⊂) 규칙 밖 0**(엄격) / 과잉 규칙 설명 / external stub 7개(zapamcom10020~10300) 생성 확인.
- [ ] **T019** [SC-002][US2] **R/W 실측** — READS/WRITES 양방향. **누락 규칙 밖 0**(엄격) / 과잉 external·잔여로 설명 / 비-교집합 전건 프로파일 근거(조용한 삼킴 0). 정확일치 아님(겹침+차이 설명).
- [ ] **T020** [SC-004][US3] **캐싱 실측** — 프로파일 승격 후 노드당 cache_read>0(세션 JSONL). **★scan 자기보정 루프 + 잔여 루프 다수 라운드 이후에도** 노드 루프 cache_read>0 유지(조임#3 — scan/잔여가 후속 캐싱 안 깸). 프리픽스 해시 노드 간 동일(byte-stable).
- [ ] **T021** [P][SC-005] **purity 재증명(FR-019)** — `skillkit/` grep `anthropic|openai|api_key|http` 0건. verify 실행·apply·ddl에 LLM 0(scan/잔여 "제안"만 메인 루프).
- [ ] **T022** [P][SC-003] **glossary 씨앗 실측** — scan-domain이 관찰한 상태코드 계열(결제수단·인증구분 등) 빠짐없이 씨앗에 산출(관찰분 누락 0). Framework·DBMS 각 1회.
- [ ] **T023** [SC-006][SC-007] throwaway 가드(**FR-020**: skill 밖 전거부·정답지 읽기전용) + 출력 NDJSON·스키마 1:1(**FR-018**) 확인. `quickstart.md` 완주.

**Checkpoint**: 003 완료 — CALLS/READS/WRITES 정답지 대조 통과 + 캐싱 보전 + purity + 전속성.

---

## Dependencies & Execution Order

- **T001(GATE)** → 통과 전 T010·T014 금지. 003 최대 리스크 우선 격파.
- **Phase 2(setup)** → Phase 3(코어) → Phase 4(CLI) → Phase 5(scan) → Phase 6(잔여) → Phase 7(실측).
- **T017 → T018·T019 (명시)**: 대조 스크립트(--edge + 근거 출력)가 CALLS·R/W 실측의 도구 → **T018·T019는 T017 완료에 의존**(스크립트 없이 실측 시도 금지).
- **T014 의존사슬 (명시)**: T014(프로파일 승격) ← **T001**(승격 방식 a/b) + **T007**(scan_profile 저장) + **T011·T012**(승격할 산출물 = scan-structure/domain 프로파일). 넷 다 선행돼야 T014 착수.
- **US 매핑**: US1(CALLS)=T006·T010·T018 / US2(R/W+자기보정+잔여)=T004·T005·T008·T009·T010·T015·T016·T019 / US3(scan-domain+승격)=T001·T007·T012·T014·T020·T022.
- **[P] 병렬**: T002·T003 / T004·T006·T007 / T012·T013 / T021·T022.

## 사용자 조임 3개 반영 위치
1. **call분류 verify 비대칭 명시** → T006 docstring + "call분류 검증=FR-012+T017 근거요구".
2. **#4 프로파일 주입 spike를 T001급 GATE** → Phase 1 전체(references=프리픽스냐 서픽스냐 실측, (a)/(b) 판정).
3. **잔여 루프 offload+캐싱** → T016(샘플=CLI 제공·메인 컨텍스트 비움) + T020(잔여 다수 라운드도 cache_read>0).

## Notes
- 커밋은 사용자 요청 시만(현재 002·003 전부 로컬 미커밋).
- 모델 Sonnet 고정·effort 직접. Windows cp949→utf-8, 경로 D:/·C:/.
