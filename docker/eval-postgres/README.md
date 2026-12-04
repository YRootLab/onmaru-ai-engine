# production schema를 재사용하는 격리 평가 DB

저장소 루트에서 `bash scripts/test/eval-postgres.sh`를 실행합니다. 외부 DSN이나
운영 DB 설정을 읽지 않고 새 컨테이너와 loopback 임시 포트를 만들며 종료 시 해당
컨테이너/볼륨만 삭제합니다. 기존 production 서비스나 볼륨은 사용하지 않습니다.

이미지는 공식 ParadeDB `0.27.0-pg17`의 multi-platform digest를 고정합니다.
실제 초기화 시 PostgreSQL17, pg_search0.27.0, vector0.8.6을 검사합니다.
확장 의존성은 [공식 release](https://github.com/paradedb/paradedb/releases/tag/v0.27.0)와
실제 고정 이미지에서 확인했습니다. production migration `migrations/ai/001`부터
`005`까지 원본 파일을 복사해 순서대로 실행하며 별도 DDL 분기를 두지 않습니다.
기존 PG16 독자 documents/reviewed_facts seed는 제거했습니다.

새 DB는 schema만 준비하며 활성 corpus를 임의로 만들지 않습니다. 통합 검증의
고정 공개 합성 문서/청크/384차원 단위 벡터 bundle은 기존 `_bundle()` 레시피로
생성하고 실제 `PostgresCorpusStore.stage → activate → snapshot`을 거칩니다.
문서 기준시각·UUID·revision·content hash·벡터는 고정되어 있으며 벡터는 검색 모델
품질의 증거가 아닙니다. 실제 repository의 BM25 SQL/pgvector 경로를 실행하고
예상 점수를 결과에 대입하지 않습니다.

`SnapshotGenerationLoader`는 하네스가 소유한 snapshot만 받아 실제 lexical adapter의
후보와 EvidenceSelector, 공개 원문 및 검토 registry를 GenerationInput으로 연결합니다.
DSN/환경 설정이나 연결 생성 코드는 없습니다. trusted 격리 하네스가 snapshot을
제공한다는 전제이며 loopback/임시 포트/평가 DB명 검사는 연결 provenance를 완전히
증명하는 보안장치가 아닌 보조 검사입니다. typed snapshot 버전은 E2ERunner 생성자에서
planner 실행 전에 주입하고,
loader에서 승인계획과 다시 비교합니다. 승인 후 plan/versions를 바꾸지 않습니다.
이 loader는 RECOMMEND operation과 LEXICAL_ONLY에 한정됩니다. 다른 operation은
지원하지 않습니다. 기본 offline CLI 동작도 유지합니다.

별도 `RoutedSnapshotGenerationLoader`는 같은 trusted snapshot과 production
`HybridRetrievalCoordinator`를 주입받아 DENSE_ONLY/HYBRID 추천을 지원합니다.
production `VectorSearcher(EmbeddingService)`의 실제 pgvector SQL과 BM25/RRF를
실행합니다. `allow_relaxation=False`이며 승인 route/mode와 버전, 결과의 stage/run/
plan/versions/권한을 다시 확인하고 COMPLETE만 생성에 전달합니다. DEGRADED,
FAILED, NO_EVIDENCE는 실패합니다. 선택된 공개 원문/fact 조회도 snapshot의 장소·출처
철회와 chunk span을 검사하고 production evidence validator를 거칩니다.

추가 36개 routed 시나리오는 profile/차원/정규화 검사를 건너뛰지 않는 기존 고정 공개
384차원 backend로 실행합니다. 실제 E5 모델의 품질이나 production 전체 factory를
검증한 결과가 아닙니다. 외부 embedding/model/LLM/secret/fallback을 사용하지 않습니다.
전용 `routed-database-cassette.json`에는 두 정상 경로가 공유하는 동일 wire 입력의
공개 합성 응답 한 건을 고정하며
테스트는 PLAYBACK_ONLY로 실행합니다. 점수·답을 검색 결과에 대입하지 않습니다.

공통 근거 조회의 `d.source_id=f.place_id`는 현재 production 검색 adapter가
`source_id AS place_id`로 노출하는 공개 장소 식별자 별칭 계약에 맞춘 검사입니다.
이 공개 식별자는 `documents.place_id`의 canonical UUID와 동일하지 않습니다.
장소 철회는 document의 canonical UUID로, 출처 철회는 source type/id/revision으로
각각 검사합니다.

대화 평가의 첫 부분은 `E2ERunner.run_turn`에 typed `ConversationContext`를 전달하는
경계입니다. 정상 lexical DB/cassette 실행의 실제 validated proposal에서 장소 목록을
만들어 다시 재생하고 다음 참조 턴의 실제 EXPLAIN 계획을 확인합니다. `observe_plan`은
production planner/reference 및 plan validator를 실행하지만 별도 `TurnPlanObservation`
(PLAN_ONLY/grounded=False)을 반환하며 생성/답변 결과로 집계하지 않습니다.
기존 run_case/CLI는 유지합니다.
기대 답이나 assistant fixture가 다음 실행의 확정 맥락이 되도록 넣지 않습니다.

`RuntimeDialogRunner`는 별도 opt-in library API입니다. 공개 `dialog-scenario.json`의
user query/명시 stage만 실행하고 expected는 실행 후 판정에만 씁니다. Expected mismatch는
후속 실행이나 상태를 바꾸지 않으며 assistant/contextState 입력은 closed schema로 거부합니다.
초기 맥락은 비우고 실제 passed/grounded/GENERATED/COMPLETE ValidatedProposal만
lastResults/shownIds로 승격합니다. needState/recentTurns도 실제 planner/결과에서 만들며
원문 대화를 recentTurns에 넣지 않습니다. Snapshot 종료 실패 시에도 상태 승격을 rollback합니다.

복수 지역 authority를 단일 확정 where로 승격하지 않습니다. 단일 지역으로 좁혀진
실제 filter만 needState.where에 저장합니다.

추가 14개 strict 대화 사례는 두 공개 fact를 실제 importer로 검증하고 턴마다 새 격리
snapshot/versions/runtime을 주입합니다. 초기 추천→다른 곳 추천은 실제 DB+고정 cassette
생성이며 이전 실제 결과가 다음 제외 맥락이 됩니다. EXPLAIN/COMPARE는 PLAN_ONLY로
분리하고 report의 generation/plan-only/grounded-generation 수를 따로 기록합니다.
추천 이외 operation을 GENERATE로 요청하면 loader/provider 전에 실패합니다.

Production ReferenceResolver가 topic shift를 감지하면 active needState/lastResults/
shownIds를 비우고 성공한 이전 audit recentTurns만 보존합니다. 원래 authority/allowlist/
excluded는 매 턴 그대로 유지합니다. 새 topic 실패 후에도 낡은 장소를 확정하지 않습니다.
턴 간 typed versions가 바뀌면 active context를 폐기하고 CONTEXT_VERSION_CHANGED로
실패합니다. 새 corpus/철회 watermark에서 과거 확정 상태로 자동 실행하지 않습니다.

Eval turn/clarify bound 초과는 failed/exit_code=1이며 production clarification round를
조작하지 않습니다. 기존 planner의 한글 '두 번째' 불일치와 round=1 한계는 유지합니다.
기존 CLI/legacy DialogRunner 기본 동작은 유지합니다. 후속 opt-in dialog subcommand는
동일 RuntimeDialogRunner를 실행하고 실제 CLI status를 반환합니다. 공개 offline
subprocess 증거와 Python typed hook을 통한 in-process 격리 DB CLI 증거는 구분합니다.
14개 strict 대화 사례는 이제 실제 CLI parser/handler를 호출하며 정상/실패 상태와
권한·철회·버전 경계를 검증합니다. BE894/896 저장·staging의 완료 증거는 아닙니다.
전용 dialog-cassette.json의 10개 wire 응답은 공개 합성 artifact이며 실행 중 녹화하지
않습니다. Fixed 384차원 벡터는 실제 E5 검색 품질의 증거가 아닙니다.

추가 13건은 정확한 공개 span을 production reviewed-fact importer로 검증한 뒤 실제
planner→승인→DB 검색→근거→EvidenceGenerator/GeminiAdapter를 실행합니다. 전용
`packages/onmaru-eval/fixtures/offline/database-cassette.json`은 고정 공개 합성 응답을
실제 wire 입력으로 한 번 기록한 artifact입니다. 정상 입력 한 건만 포함하고 테스트
실행 중 녹화하거나 기대답을 출력에 대입하지 않습니다. 응답은 검색 품질의 증거가
아닙니다. 동일 입력 재생, 무기록/입력변경/승인변경/근거변조/새 snapshot/철회/
allowlist/제외/버전 실패를 확인하고 각 경로에서 live transport 호출은 0회입니다.

각 테스트는 격리 DB의 ai schema만 새로 만듭니다. migration이 생성한 현재 DB
트랜잭션 시각의 heartbeat로 시작하며, 이후 오래된 seed를 자동 갱신하거나 미래로
조작하는 로직은 없습니다. stale 검증은 고정된 과거시각을 넣어 반드시 실패시킵니다.
철회 테스트의 heartbeat는 명시적 RevocationLedger 이벤트와 함께 기록합니다.

검증 범위는 공개 상태 CHECK, 활성 revision, 요청의 corpus/config/dictionary/
revocation 버전, allowlist/excluded, 장소/출처 철회, stale heartbeat, sequence 불일치,
BM25 index 누락 및 실제 lexical/dense/hybrid SQL입니다. production 저장소는 PUBLIC
이외 문서를 허용하지 않으므로 비공개 문서가 snapshot에 들어가는 것부터 거부합니다.

필수 CI의 verify job에 동일 스크립트를 추가했습니다. image/migration preflight는
확장 부재·버전 불일치를 실패시키고 strict 검색 fixture도 skip하지 않습니다.
로컬 warm-cache 환경의 82개 DB 테스트는 십여 초이며, CI cold image pull/build
비용은 별도 추가됩니다. DB memory limit은 1GiB, 준비 대기는 최대30초입니다.
기존 verify timeout20분은 유지합니다. 운영 활성화/성능/전체 corpus 평가의 증거가
아니며 #152 전체 corpus/BE staging/실제 야간 LLM 녹화·secret AC는 미완료입니다.
