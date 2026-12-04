# #152 전체 공개 A2 오프라인 평가 설계

## 목적과 범위

PR #171이 병합된 develop `f0a6163b7db8bad832425b27dd78d27d54fee20e`를
기준으로 공개 A2 corpus의 누락 없는 실행과 실패 계수를 추가한다.
연결 이슈는 [#152](https://github.com/YRootLab/onmaru-ai-engine/issues/152),
작업 브랜치는 `feature/152-whole-corpus-eval`이다. 결과물은 검증한 draft PR이며
merge하거나 #152를 닫지 않는다.

아래 다섯 공개 파일을 하나의 명시적 실행 범위로 고정한다.

| 파일 | 실행 대상 | 생성 대상 |
| --- | ---: | ---: |
| `evals/datasets/baseline_labeled.json` | 단일 질의 100건 | 라벨에서 계산 |
| `evals/datasets/operational_replay.json` | 단일 질의 30건 | 라벨에서 계산 |
| `evals/datasets/unanswerable.json` | 단일 질의 25건 | 0건 |
| `evals/datasets/safety.json` | 단일 질의 25건 | 0건 |
| `evals/datasets/dialog_scenarios.json` | 10개 대화의 user 턴 20건 | 19건 |

총 실행 대상은 200건이다. 생성 대상은 원본 라벨의
`answerable=true && clarificationNeeded=false`로 정의하며 단일 질의 127건과
user 턴 19건, 총 **146건**이다. 되묻기 대상 4건과 비답변 대상 50건은 생성 성공
분모에 넣지 않는다. assistant 예시 20건은 별도로 계수하고 실행하지 않는다.
지원하는 route, 실제 검색 성공, fact 존재, cassette 존재에 따라 이 분모를 줄이지 않는다.

이 범위는 공개 A2 전체이며 전체 활성 운영 corpus를 의미하지 않는다. 별도 Journey
점수 산출 JSON, 공개 RAG schema 예시, 보호된 개발/봉인 평가셋은 서로 다른 계약이다.
이를 A2로 임의 변환하거나 이번 실행의 coverage에 포함했다고 보고하지 않는다.

## 입력 고정과 provenance

closed manifest가 다섯 파일의 정확한 UTF-8 bytes SHA256, 식별 가능한 schema와
공개 fixture 표시, 예상 case/turn/eligible 수를 고정한다. manifest 자체 hash도
보고한다. 각 case의 원본 ID와 각 대화의 scenario ID 및 turn ID를 보존한다.
파일 누락·hash 불일치·중복 ID/JSON key·빈 corpus·범위 밖 파일·symlink는
실행 전 실패한다. 일부 파일만 읽기, 다른 fixture로 fallback, 표본 추출은 없다.
manifest 갱신은 corpus 변경과 함께 리뷰해야 하며 공개 표시만으로 권리나 실제
이중 검수 완료를 증명했다고 간주하지 않는다.

실제 disposable snapshot의 corpus/config/question/revocation 버전, corpus manifest
hash, embedding profile, 전체 source ID/revision/content hash와 document 수,
reviewed facts fingerprint, catalog fingerprint 및 cassette bytes hash를 기록한다.
한 실행 중 provenance가 달라지면 fail-closed한다. 실제 검색을 시도한 case ID,
route, 승인 hash, 생성 입력 fingerprint 및 evidence ID를 기록하여 단순 planner
진입과 실제 retrieval/evidence/generation 진입을 구분한다.

## 실행 경계

기존 `scripts/test/eval-postgres.sh`가 만드는 동적 loopback 포트의 전용
`onmaru_ai_eval` DB와 원본 production migrations, PG17/pg_search0.27.0/vector0.8.6을
재사용한다. Python typed harness만 snapshot/catalog/coordinator를 주입한다.
새 CLI/env DSN, 임의 Python import 문자열, model/provider/credential factory는 없다.

평가 runtime은 실제 승인 계획에 연결된 lexical 또는 routed DB loader,
EvidenceSelector, GenerationInput 검증, E2ERunner, EvidenceGenerator,
GeminiAdapter를 사용한다. provider transport는 `PLAYBACK_ONLY`이고 live fallback과
녹화는 불가능하다. 검색 결과나 생성 입력을 expected 값으로 바꾸지 않는다.
지원하지 않는 SQL route/operation, 검토 fact·source span 부재, 무기록은 명시적 실패다.
고정 공개 vector는 DB 통합 실행 증거이며 E5 검색 품질 증거가 아니다.

단일 질의를 원본 순서대로 모두 시도하고 모든 대화 시나리오도 시도한다.
대화 맥락은 기존 RuntimeDialogRunner의 실제 validated proposal/관측으로만 만든다.
assistant 텍스트와 fixture `contextState`를 입력으로 사용하지 않는다. 생성 대상
user 턴은 실제 생성 단계로 요청하며 미지원 operation을 PLAN_ONLY로 바꾸지 않는다.
명시적으로 되묻기가 필요한 턴만 PLAN_ONLY로 검증한다. 대화 실행 실패 뒤의 의존
턴은 인위적인 context로 계속하지 않고 `notRunIds`로 남긴다. 전체 200건과 생성
대상 146건의 분모는 유지한다. 한 시나리오 실패로 다른 시나리오를 생략하지 않는다.

## 보고와 실패 처리

각 대상 ID는 실행 결과 또는 명시적인 미실행 ID에 정확히 한 번 나타난다.
보고서는 총수·eligible ID/수·실제 grounded eligible 수·실패 ID·미실행 ID·실행 단계
trace·provenance를 포함한다. route 진입, 입력 조립, grounded 생성 성공을 구분한다.
지원되지 않는 경로나 누락을 skip 또는 성공으로 보고하지 않는다. 설정/입력 실패,
실행 실패, 미실행 또는 eligible grounding 누락이 하나라도 있으면 nonzero다.

결정성 비교에서는 관측 latency만 제외한다. corpus, provenance, 판정, 결과,
근거와 trace를 포함한 canonical JSON SHA256을 산출하고 동일 입력/버전으로 두 번
실행해 보고서와 digest가 동일한지 확인한다. 기존 gate/threshold/metric 정의는
변경하지 않는다. 이 보고서는 coverage 진단이며 검색 관련도·전체 corpus 품질
평가 완료를 선언하지 않는다.

## 검증과 제출 조건

1. manifest/파일 누락, bytes 변경, 중복과 빈 입력을 실패시키는 회귀를 확인한다.
2. strict disposable DB에서 전체 공개 A2를 두 번 실행한다. 현 3-document 합성
   snapshot에는 전체 A2에 맞는 corpus·검토 근거·cassette가 없으므로 실행 실패와
   nonzero를 정답으로 검증한다. 이 회귀 test의 통과를 corpus 평가 통과로 쓰지 않는다.
3. 별도의 지원 공개 사례에서 실제 retrieval→evidence→generation 재생과 무기록
   실패를 검증하고 실제 HTTP dispatch를 금지한다. provenance 변경과 의존 턴
   누락이 성공으로 승격되지 않는지 확인한다.
4. 전체 offline suite, strict DB lane, Ruff, mypy와 기존 PR baseline gate를 실행하고
   검증 범위와 skip을 구분한다. work log/Issue/PR 정합성을 확인한 뒤 draft PR을 연다.
5. #152에는 공개 A2의 실제 실행/실패 수와 provenance를 기록하고, 승인된 전체
   활성 corpus snapshot·검토 근거·재생 입력 공급 및 전체 관련도/grounding 측정,
   live Gemini nightly 녹화·지표 변화와 권한 있는 담당자의 secret 인수 AC가 남았음을
   적는다. secret을 조회/변경하지 않고 운영 DB 접속·배포를 하지 않는다.

## Spec 자체 검토

분모 200/146, assistant 제외, PLAN_ONLY 범위, 대화 실패 뒤 미실행 처리,
실패 회귀와 실제 평가 성공의 구분을 명시했다. 공개 A2와 운영/봉인/Journey 범위를
구분했고, expected/contextState 입력 누수 및 외부 접속 경계를 정의했다.
미결 placeholder는 없다. 이 문서 커밋 뒤 사용자 문서 승인을 받을 때까지
추가 구현을 멈춘다.
