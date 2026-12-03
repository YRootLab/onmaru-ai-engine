# 공개 A2 전체 offline 실행의 coverage와 실패 (#152)

2026-12-03, PR #171 merge `f0a6163` 기반의 공개 A2 전체 실행이다. 전용 disposable
PG17/pg_search0.27.0/vector0.8.6과 원본 production migrations의 실제 snapshot을
사용했다. **A2 평가는 실패(exit1)**했다. 이 실패를 검증하는 회귀 테스트가 통과한
것이며, 전체 corpus 검색 품질 또는 운영 준비가 완료됐다는 의미가 아니다.

## 실제 계수

| 관측 | 결과 |
| --- | ---: |
| 단일 질의 | 180 |
| 대화 시나리오 / user 턴 | 10 / 20 |
| 총 대상 ID | 200 |
| 생성 대상 (`answerable && !clarificationNeeded`) | 146 |
| 실행 결과가 있는 ID | 191 |
| 이전 대화 실행 실패로 미실행된 의존 턴 | 9 |
| 실패 또는 미실행 ID | 149 |
| 실제 DB retrieval 시도 | 97 (HYBRID 80, DENSE_ONLY 17) |
| 조립된 생성 입력 / grounded eligible | 0 / 0 |
| 실행 입력에서 제외한 assistant 예시 | 20 |
| 명령 종료 | 1 |

분모 146에는 snapshot/검토 근거/recording/operation 지원이 없는 사례도 남긴다.
실제 single-turn outcome은 ERROR109, NECESSARY_CLARIFICATION50,
UNNECESSARY_CLARIFICATION21이다. 대화 user 턴 11개에는 실제 관측이 있고 9개는
`notRunIds`다. 명시적으로 되묻기가 필요한 라벨은 `executionPassed`로 별도 판정하며
기존 E2E outcome·지표의 정의를 바꾸지 않는다. 검색 진입·입력 조립·grounded 생성을
섞어 성공으로 세지 않는다. 검색 관련도/정답 장소 품질은 측정하지 않았다.

## 재현과 provenance

[`datasets/README.md`](../datasets/README.md)의 strict 명령이 전체 A2를 두 번
실행하고 보고서 equality와 digest equality를 확인한다. 전체 report는 pytest 전용
임시 디렉터리의 `test_entire_public_a2_reports_0/whole-public-a2.json`에서 재생성한다.
기존 PR gate는 planner/qu gate이며 이 전체 A2의 생성 성공을 의미하지 않는다.

구현 commit `2664765`의 로컬 검증은 focused18 passed,
offline1487 passed/136 skipped, 별도 strict90 passed/0 skipped이다. Ruff,
mypy268 source files, 원본 dataset integrity/PII/leakage, shell version tests,
기존 PR baseline12 gate와 diff check도 통과했다. Offline의 DB skip을 strict 결과와
합쳐 성공 수를 부풀리지 않는다. 제출은
[draft PR #172](https://github.com/YRootLab/onmaru-ai-engine/pull/172)이며 exact-head
GitHub CI와 외부 리뷰는 PR에서 별도로 확인한다.

- 공개 A2 manifest hash:
  `sha256:8e2e089523f0226cd817a45e3cb5fc8ffb21075ee5e3a5a3798dc45fc6bfa3ac`
- 동일 두 실행의 result hash:
  `sha256:1ea9b8ac1958212d97396371a41620d0c8a324329b8fd5389db6a3e7629dbd08`
- snapshot corpus revision: `pg-search-route-integration`, documentCount3,
  reviewedFactsCount0, profile `integration-e5-384` (고정 합성 vector).
- snapshot manifest hash:
  `sha256:f953e481b985cd3ff178d729ede7e6f1c19886694bf60702e38d94204c74bc25`
- cassette bytes hash:
  `sha256:aef6c1158f0685049da8d4458ee67af21f519c342e79bed8a96bcfccd2a234dd`

보고서는 다섯 dataset의 파일 hash, 200개 대상의 결과 또는 미실행 ID, eligible ID,
원천 ID/revision/content hash, snapshot 버전, fact/catalog/cassette hash와 승인·입력·
근거 trace를 포함한다. 비결정적인 latency만 제거한다. 승인/원문/근거/생성 결과와
대화 상태는 digest에 남는다. runtime provenance가 바뀌면 성공한 것으로 보고하지 않는다.

별도의 지원 공개 `db-bukchon` 사례는 실제 stage/activate/snapshot 검색과 검토 fact
import를 거쳐 EvidenceSelector→GenerationInput→EvidenceGenerator/GeminiAdapter의
고정 cassette로 grounded 생성에 성공했다. recording을 제거하면 동일한 DB 생성
입력까지 조립한 뒤 실패하며 HTTP fallback은 없다. 원문 hash 변조와 실행 중
cassette bytes 변경도 실패한다. 이 좁은 성공을 위 A2 결과에 대입하지 않는다.

기존 production evidence fallback의 오류도 드러났다. 전체 실행의 97개 retrieval
시도는 최종 `generationError=InFailedSqlTransaction`이고 22개 실행은
`UNSUPPORTED_OPERATION`이다. 현재 `EvidenceSelector`의 검토 fact가 없는 Tier B
fallback SQL은 `ai.chunks`에 없는 `c.place_id`를 참조한다. 해당 예외를 내부에서
삼킨 뒤 같은 transaction으로 후속 SQL을 실행하는 구조가 관측된 aborted transaction과
일치한다. 이는 코드·schema 대조에 따른 원인 추정이며, 모든 실패를 데이터 부재만으로
분류하지 않는다. 이번 승인 범위에서는 production evidence policy/SQL을 수정하지
않았고 아래 #152 잔여 조건과 `improvements.md`에 연결했다.

## 전체 corpus 완료를 막는 정확한 잔여 조건

저장소의 strict bundle은 테스트 코드의 공개 3문서 `_bundle()`이다.
`tests/corpus/source_sync/fixtures/public-manifest.json`은 본문을 포함하지 않는 1문서
합성 intake 예시이고, RAG gold fixture의 원천 hash는 placeholder라고 명시돼 있다.
Journey 점수 JSON은 production-schema source/chunk/fact/embedding bundle이 아니다.
현재 공개 A2의 정답 TourAPI ID와 일치하는 전체 승인 원문/검토 fact/cassette를 가진
로컬 활성 bundle은 이 조사·실행에서 확보하지 못했다. 승인된 외부/staging에 그
bundle이 존재하는지는 확인하지 않았다. private 경로를 찾거나 읽지 않았다.

1. 권한 있는 corpus 담당자가 공개 자격·권리·불변 source bytes/hash·revision·철회
   watermark·catalog·embedding profile 및 전체 case 매핑이 승인된 snapshot/bundle을
   제공해야 한다. 이 작업에서 fixture나 기대 장소를 꾸며 전체 corpus로 승격하지 않는다.
2. 146개 eligible와 실제 대화 operation에 맞는 검토 근거·지원 실행 경로·입력 버전의
   cassette가 필요하다. 현재 HYBRID/DENSE/LEXICAL 추천 loader의 지원 범위 밖인
   SQL/EXPLAIN/COMPARE/REFINE을 성공이나 PLAN_ONLY로 바꾸어 세지 않는다.
3. 공급된 전체 활성 corpus를 원본 migrations에 stage/activate하고 모든 eligible에
   실제 retrieval/evidence/generation, grounding/관련도 및 다회대화 품질을 측정해야 한다.
   현재 146/146 grounding 누락과 9개 미실행 의존 턴을 해소하고 재실행 증거가 필요하다.
   Tier B의 잘못된 column 참조·예외 뒤 transaction 처리도 별도 production 회귀로
   확인·수정해야 하며, 그 오류를 missing-cassette나 품질 실패로 치환하지 않는다.
4. 실제 Gemini 2.5 Flash nightly 녹화 갱신·지표 변화 및 권한 있는 담당자의 Actions
   secret 설정/접근 인수 증거는 별도 승인 작업이다. nightly는 계속 preflight만 수행한다.

Secret 조회/변경, live provider/model API, 운영 DB, 다른 worktree/repository와 배포를
사용하지 않았다. #152를 닫지 않고 draft PR로 부분 구현과 실패 증거만 제출한다.
