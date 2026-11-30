# 기존 관문과 단계별 관측의 의미

#118은 답할 수 있는 질의를 거절하는 비율을 요구합니다. 기존 구현은 기대값
불일치와 실행 오류도 FRR에 포함했습니다. 호환성을 위해 기존 관문은 유지합니다.

- AQR: `passed AND ANSWERED / 답변 가능한 사례`. qu/plan의 ANSWERED는 단계
  기대값 검증 통과를 뜻하며 실제 답변 생성 성공을 뜻하지 않습니다.
- FRR: `FALSE_REJECTION 또는 UNNECESSARY_CLARIFICATION 또는 실패한 ERROR /
  답변 가능한 사례`. 실패한 EXPECTATION_MISMATCH는 이전 ERROR와 동일하게 포함합니다.

임계값·기대 결과·코퍼스·baseline은 변경하지 않습니다. EXPECTATION_MISMATCH는
슬롯·필터·경로 비교를 완료했지만 기대값과 다른 결과입니다. `passed=False`를
유지하고, 이번에 수정한 qu/plan 경로의 ERROR는 실행 실패와 구분합니다.

`stageObservations`는 `stage-observations.v1`이며 관문에서 읽지 않습니다.

| 필드 | 분자 | 분모 |
| --- | --- | --- |
| explicitRejectionRate | FALSE_REJECTION 또는 UNNECESSARY_CLARIFICATION | 답변 가능한 사례 |
| executionErrorRate | ERROR | 해당 runner의 전체 사례 |
| expectationAccuracy | 정상 경로 기대값 비교를 완료하고 통과한 사례 | expectationsChecked 사례 |
| searchPlanEntryRate | clarification 이외 실행 가능한 route | route가 관측된 답변 가능한 사례 |
| groundedAnswerRate | grounded=True | grounding이 명시적으로 관측된 답변 가능한 사례 |

기대값 비교는 슬롯·필터·operation·route·retrieval mode를 포함하며 개별 슬롯별
정밀도가 아닙니다. 조기 거절 분기는 비교 표본에 포함하지 않습니다. 검색계획 진입은
DB 검색 실행이나 실제 답변이 아닙니다. CLI는 선택된 주 runner(plan 우선)의 결과를
사용하며 여러 runner를 합산하지 않습니다. 관측 표본이 없으면 null/not measured로
표시하고 분모를 만들어 0% 또는 100%로 표시하지 않습니다.

분자·측정 표본수·사례 ID를 함께 제공합니다. searchPlanEntryRate,
expectationAccuracy, groundedAnswerRate의 failedCaseIds에는 실패한 사례를 넣고,
거절률·오류율에는 해당 사건이 발생한 사례를 넣습니다. 명시적 거절률은 outcome
계약을 따릅니다. 다른 기존 runner가 FALSE_REJECTION을 다른 의미로 쓰는 경우는
별도 runner 의미 전환이 필요하며 여기서 조용히 변경하지 않습니다.

develop 0c23ed8의 동일 A2 코퍼스 실측 명령:
`uv run onmaru-eval run --suite a2 --output /tmp/a2.json --no-gate`

변경 전후 기존 AQR은 0/130, FRR은 128/130입니다. 새 관측값은 명시적 거절
21/130, 실행 오류 0/180, 기대값 정확도 0/107, 검색계획 진입 109/130이며 실제
근거 답변은 미측정입니다. 이 값은 당시 실측 증거이고 회귀 테스트에 실패율을 고정하지
않습니다. 실제 코퍼스 회귀는 같은 실행 결과를 이전 ERROR 분류로 변환한 호환 view와
새 계산의 기존 AQR/FRR 전체 값을 비교합니다. 정확한 의미별 분자·분모·실패 ID는
합성 교차사례로 검증합니다. 새 지표로 관문을 대체하려면 별도 baseline migration이
명시적으로 필요합니다.
