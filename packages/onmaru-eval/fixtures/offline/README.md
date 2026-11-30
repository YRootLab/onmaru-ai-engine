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

이 예제는 DB 검색이나 다회대화를 실행하지 않습니다. #152의 production corpus
schema snapshot/DB retrieval, dialog, 실제 야간 녹화·지표 변화 증거는 남아 있으며
live에는 기존 자격 증명 설정이 필요합니다. 이 fixture는 schema/CLI 통합 회귀용
소규모 표본이며 전체 품질 baseline을 대체하지 않습니다.
