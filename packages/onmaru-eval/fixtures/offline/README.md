# 공개 offline 생성 CLI 예제

다음 명령은 secret이나 네트워크 없이 실제 planner 승인 검증과
GeminiAdapter → EvidenceGenerator의 응답·근거 검증을 실행합니다.

```sh
uv run onmaru-eval run --suite pr --runners e2e \
  --input packages/onmaru-eval/fixtures/offline/cases.json \
  --offline-runtime packages/onmaru-eval/fixtures/offline/runtime.json \
  --output /tmp/onmaru-offline.json
```

`--no-gate` 없이 기존 PR 관문을 적용합니다. 공개 합성 생성 사례와 안전/범위
거절 사례를 함께 실행하며, 실제 E2E 결과에 원래 태그를 보존해 안전 지표를 측정합니다.

설정 schema는 `eval-offline-runtime.v1`입니다. `publicFixture: true`,
`cassette`, `inputs`(caseId → 고정 GenerationInput)가 필수입니다. 임의 추가
필드나 live/record mode는 허용하지 않습니다. `cassette`는 설정 파일 디렉터리를
기준으로 한 상대 경로이며 같은 디렉터리 밖으로 나가거나 절대 경로를 쓸 수 없습니다.
동작 중 작업 디렉터리가 바뀌어도 설정 기준 경로는 유지됩니다.

공개 합성 입력/응답만 검토해 사용해야 합니다. `publicFixture` 표시는 자동 개인정보
검사가 아닙니다. runtime.json의 승인계획은 fixture 준비 시 실제 planner가 만든
계획과 동일한 고정 artifact입니다. CLI 실행 중 승인계획이나 기대 답변을 치환하지
않으며, 실제 승인결과가 다르면 실패합니다. 근거 allowlist·source span·검토 사실은
production validator를 통과해야 합니다. 이 offline 승인은 Spring의 실제 권한
발급 실행 증거가 아닙니다.

cassette.json은 공개 합성 provider 응답을 실제 Adapter/Generator로 검증해 만든
기록입니다. 실 Gemini 호출로 녹화한 결과가 아닙니다. CLI는 PLAYBACK_ONLY이고
HTTP client/live transport를 주입하지 않습니다. 설정 오류·중복 caseId·입력 누락·
승인 변조·누락 cassette는 nonzero입니다. 정상 재생도 파일을 수정하지 않습니다.

위 단일턴 예제는 DB 검색이나 다회대화를 실행하지 않습니다. #152의 production corpus
schema snapshot/DB retrieval, dialog, 실제 야간 녹화·지표 변화 증거는 남아 있으며
live에는 기존 자격 증명 설정이 필요합니다. 이 fixture는 schema/CLI 통합 회귀용
소규모 표본이며 전체 품질 baseline을 대체하지 않습니다.

명시적으로 선택하는 실제 다회대화 CLI는 다음과 같습니다.

```sh
uv run onmaru-eval dialog \
  --scenario packages/onmaru-eval/fixtures/offline/dialog-cases.json \
  --offline-runtime packages/onmaru-eval/fixtures/offline/dialog-runtime.json \
  --output /tmp/onmaru-dialog.json
```

`dialog-cases.json`은 closed public scenario이고 각 turnId는 고유합니다.
`dialog-runtime.json`의 공개 GenerationInput은 격리 DB 검색 결과에서 추출한 고정
artifact입니다. 이 OS CLI 경로의 backend는 PUBLIC_OFFLINE이며 DB 검색을 재실행하지
않습니다. 실제 planner의 매 턴 승인과 materialized 입력의 승인이 같아야 생성합니다.
초기 추천과 다른 곳 추천은 실제 EvidenceGenerator의 PLAYBACK_ONLY 응답으로 context를
만들고 EXPLAIN은 PLAN_ONLY입니다. expected는 실행 후 판정에만 쓰입니다.

각 turn의 선택적 `expected.resultPlaceIds`는 검증된 생성 proposal의 장소 ID를
**순서까지 동일하게** 비교합니다. planner의 `expected.targets`(참조 대상)와 별개이며,
GENERATE가 실제 grounded 성공한 경우에만 만족할 수 있습니다. PLAN_ONLY는 빈 목록도
만족하지 못합니다. `expected.grounded`는 실제 grounded boolean을 비교합니다.
공개 예제는 첫 추천 `p-tourapi-bukchon`, 다른 곳 추천 `p-tourapi-jeonju` 및
PLAN_ONLY의 grounded=false를 명시합니다. 보고서의 turn별 `expectation_matched`는
판정 결과이고 기대값이 없거나 실행 예외로 판정하지 못하면 null입니다.
틀린 기대값은 모든 정상 turn 실행/상태 확정 후 EXPECTATION_MISMATCH와 exit1을
만들며, 검색 입력·승인·근거·생성·후속 context를 수정하거나 grounded 횟수를 낮추지
않습니다. 이 판정은 추천 정답의 공개 합성 회귀이며 전체 corpus 품질 측정은 아닙니다.

DSN/model/secret/live/factory 문자열 설정이나 환경변수 선택 경로는 없습니다.
중복 JSON/ID, unknown key, public false, 누락 입력/기록, 경로탈출/심볼릭링크와
권한·버전·근거·철회 불일치는 실패합니다. 실패 및 평가 turn/clarify bound 초과는
실제 CLI exit1입니다. bound는 production 대화 루프 구현의 완료 증거가 아닙니다.
행동 보고서의 latencyMs만 제외해 결정성을 비교하며 기존 성능 측정/관문은 유지합니다.
기존 run/compare/legacy dialog 기본 동작과 gate 임계값은 바꾸지 않습니다.

격리 DB 검증은 Python 전용 typed DialogRuntimeHook을 명시적으로 전달해 같은 CLI
parser/handler를 in-process로 실행합니다. PYTHON_HARNESS 표시는 DB임을 보증하지
않으며, 실제 DB 증거는 strict 하네스 테스트에 한정됩니다. 이 hook은 환경이나 CLI
문자열로 선택할 수 없고 동일 scenario/권한/승인/근거 검증을 통과해야 합니다.
production BE 저장·staging, live-nightly/secret, 전체 corpus 평가는 여전히 미완료입니다.
