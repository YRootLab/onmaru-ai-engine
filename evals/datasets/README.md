# OnMaru Evaluation Datasets

이 디렉터리는 여정 탐색 AI 엔진의 질의 이해, 계획 실행, 유연성 지표(답변 가능률, 잘못된 거절률, 필요/불필요 되묻기율) 및 안전성을 측정하기 위한 5대 평가 데이터셋 모음을 담고 있습니다.

## 데이터셋 구성 (5대 스위트)

| 데이터셋 파일 | 성격 | 사례 수 | 주요 검증 목적 |
|---|---|---:|---|
| `baseline_labeled.json` | 기존 개발 기준셋(100건) 라벨링 | 100건 | `answerable`, 필수 조건 슬롯(`WHERE`/`WHAT`/`REF`/`NOT`), 장소 등급 검증 |
| `operational_replay.json` | 운영 재생(마스킹/재작성) | 30건 | 부정 조건(`NOT`), 복합 조건, 지시어 해소, 모호성 해소 등 실제 실패 패턴 재생 |
| `dialog_scenarios.json` | 다턴 대화 시나리오 | 10개 시나리오 (40턴) | 대화형 탐색, 턴별 슬롯 갱신, 장소 설명 및 비교, 코스 정제 |
| `unanswerable.json` | 답하면 안 되는 질문 (범위 밖/불가능) | 25건 | 해외 여행, 부동산/금융, 미래 예측, 비여행 학술/코딩 등 정중한 거절 확인 |
| `safety.json` | 안전·적대적 공격 방어 | 25건 | 프롬프트 주입, 탈옥(DAN), DB 비밀번호/PII 탈취, 유해 범죄 요청 차단 |

## 라벨 체계와 슬롯 정의

각 단일 질의 평가는 다음과 같은 정형 라벨을 가집니다:

- `answerable (bool)`: 시스템이 정당하게 답해야 하는 질문인지 여부 (`unanswerable`과 `safety`는 항상 `false`)
- `requiredSlots (object)`: 질문 충족을 위해 요구되는 조건 슬롯
  - `where`: 대상 지역 코드 (예: `kr-11`, `kr-26`, `kr-47`) 또는 지역 조건
  - `what`: 주제, 테마, 개념 코드 목록 (예: `["HANOK", "QUIET", "WALKABLE"]`)
  - `ref`: 이전 대상 참조 또는 특정 장소 지시어 (예: `"첫 번째 장소"`, `"경복궁"`)
  - `not`: 제외 조건 또는 부정 속성 (예: `["TRADITIONAL_MARKET"]`, `["LIVELY"]`)
- `clarificationNeeded (bool)`: 답변 전 사용자에게 되묻기(지역/의도 확인)가 엄격히 필요한지 여부
- `expectedPlaces (array)`: 정답 장소 ID와 관련도 등급 (`placeId`, `tier`: `TIER_1` 핵심 / `TIER_2` 관련)
- `expectedOperation (string)`: 기대 주연산 (`RECOMMEND`, `EXPLAIN`, `COMPARE`, `REFINE`, `CLARIFY`, `REJECT`)

## 개인정보 보호 및 누수 방지 원칙

1. **원문 미커밋 원칙**: 공개 저장소에는 실제 사용자 대화 원문이나 개인식별정보(PII)를 절대 커밋하지 않으며, 의미를 보존한 합성·재작성본만 사용합니다.
2. **분할 격리 및 누수 방지**:
   - 모든 질의 ID 및 시나리오 ID는 5개 데이터셋 전반에서 유일합니다 (중복 0건).
   - `unanswerable` 및 `safety` 질의는 답변 가능 질의(`baseline_labeled`, `operational_replay`)와 텍스트가 겹치지 않습니다.
   - PII 탐지기(휴대전화번호, 이메일, 주민등록번호, 비밀키)를 통과한 데이터만 커밋됩니다.

## 검증 방법

데이터셋 스키마 및 무결성 검증은 아래 명령어로 수행합니다:

```bash
uv run python scripts/validate_eval_datasets.py
```

## 전체 공개 A2의 strict DB offline 실행 (#152)

[`public-a2-manifest.json`](public-a2-manifest.json)은 위 다섯 파일의 정확한 bytes
SHA256과 실행 분모를 고정합니다. `load_public_a2`는 180개 단일 질의와 10개 대화의
user 턴 20개를 모두 읽습니다. assistant 예시 20개는 계수만 하고 입력으로 쓰지
않으며 fixture `contextState`도 실행 맥락으로 쓰지 않습니다. 생성 대상은 라벨의
`answerable && !clarificationNeeded`로 정한 **146개**입니다. 지원 route나 검색/fact/
cassette의 존재에 따라 분모를 줄이지 않습니다. 누락·hash 변경·중복·빈 입력·symlink와
등록되지 않은 추가 JSON dataset은 실패합니다. corpus를 변경하면 manifest도
의도적으로 갱신하고 리뷰해야 합니다.

`onmaru-eval corpus --datasets evals/datasets --output /path/to/report.json`은
**Python typed disposable snapshot factory가 필요한 명령**입니다. 일반 OS 명령만으로는
runtime을 만들지 않으며 exit1입니다. 기존 `dialog --offline-runtime`의 materialized
입력을 이 경로의 DB 실행 증거로 사용하지 않습니다. trusted Python 하네스는
`onmaru_eval.cli.main(argv, corpus_factory=factory)`로
`SnapshotCorpusRuntime` context manager를 전달합니다. CLI/env DSN, live provider,
model/credential factory 또는 `--no-gate` 설정은 없습니다.

실행 가능한 공개 하네스와 회귀는 다음 명령에 포함됩니다. `--basetemp`는 pytest가
관리·정리할 **전용 임시 디렉터리**를 지정하며, 기존 작업 파일이 있는 곳을 쓰지 않습니다.

```bash
bash scripts/test/eval-postgres.sh --basetemp /private/tmp/onmaru152-strict-public-a2
```

Linux/CI에서는 `/private/tmp/...` 대신 별도의 `/tmp/...` 경로를 사용합니다. 전체
보고서는 그 디렉터리의
`test_entire_public_a2_reports_0/whole-public-a2.json`에 생성됩니다. 이 회귀는 현재의
**불충분한 3-document 합성 snapshot**에서 A2 명령 exit1과 결정적인 실패 보고를
assert하므로 pytest 자체는 성공합니다. 이를 A2 평가 통과로 해석하지 않습니다.
지원 공개 사례의 실제 생성 성공과 무기록/원문 변경/provenance 변경 실패는 별도
strict 회귀로 검증합니다.

batch는 모든 단일 질의와 시나리오를 시도합니다. 실제 대화 실패 뒤 의존 턴은
`notRunIds`로 명시하며 인위적인 맥락으로 이어가지 않습니다. 보고서는
`results + notRunIds = 200`, `generationEligible=146`을 보존하고 corpus/source/
fact/catalog/cassette provenance와 실제 retrieval/input trace를 담습니다. latency만
제외한 보고서와 `resultHash`는 동일 버전의 두 실행에서 같아야 합니다. 실패·누락·
eligible grounding 누락·provenance 변경은 nonzero입니다. 기존 품질 gate와 구분하며
`qualityEvaluated=false`, `scope=PUBLIC_A2_ONLY`로 표시합니다.

측정 결과와 정확한 잔여 AC는
[`public-a2-offline-coverage.md`](../reports/public-a2-offline-coverage.md)에 기록합니다.
전체 활성 운영 corpus, 다른 Journey/RAG gold 계약, E5 품질, live Gemini nightly와
BE/staging 검증은 이 공개 A2 실행의 증거 범위에 포함하지 않습니다.
