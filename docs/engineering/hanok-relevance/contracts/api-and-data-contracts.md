# 계획과 저장 결과의 경계

| 기능 | 검사 필드 | 책임 |
|---|---|---|
| FEAT-01 | regionCodes | 지역 별칭 뒤의 조사와 단어 경계를 검사한다. 모델이 지역을 생략해도 규칙으로 확인한 서울을 유지한다. |
| FEAT-02 | categoryCodes · title | 산책이면 허용 범위 안에서 역사 유적 분류도 찾는다. 검색 후 지역과 이름을 확인하고 카페와 숙소를 거른다. |
| FEAT-03 | orderedRefs · unverifiedConditions | 생성에 넘길 출처와 장소 ID를 제한한다. 네 곳에 못 미치면 부족 수를 알리고 우천·한적함은 근거를 별도로 확인한다. |

승인된 지역과 분류 안에서 ai.documents의 공개 문서만 읽는다. GET /api/v1/explorations/{id}/turns에서 본인 세션의 orderedRefs와 응답을 확인한다. 인증 오류와 빈 후보를 구분한다. 내부 unverifiedConditions가 화면에 전달되는지는 별도 검증한다.
