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
