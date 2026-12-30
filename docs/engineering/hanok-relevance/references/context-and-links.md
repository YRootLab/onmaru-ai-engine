# 검증 출처

[이슈 #209](https://github.com/YRootLab/onmaru-ai-engine/issues/209) · [코드 변경 #219](https://github.com/YRootLab/onmaru-ai-engine/pull/219) · [기존 분석](../../../hanok-query-209.md)

회귀 테스트는 tests/query/test_planner.py, tests/query/test_llm_parser.py, tests/retrieval/test_hybrid_query_separation.py를 참조한다. 운영 세션 식별자와 인증 정보는 보관하지 않는다.

## 같은 화면에 연결된 두 경로

Plan/Execute를 사용하면 AI가 제안한 조건을 서버가 승인하고 공개 문서와 출처를 검증한다. 기존 경로에서는 서버가 먼저 뽑은 ID만 AI에 보낸다. 목록 밖의 장소를 선택할 수 없어 후보 단계에서 누락된 북촌은 문장 생성으로 복구되지 않는다. 서버 오류 시 대체 경로도 같은 후보 조회를 사용한다. 운영 플래그의 기본값은 꺼짐이며 실제 값은 확인하지 않았다.

백엔드에서도 같은 조사 누락이 있었다. ExplorationIntakePolicy는 지역 사전으로 첫 질문을 읽는다. 기존 여정 경로의 JdbcJourneyCandidateProvider는 이 결과에 기대며, 최대 12건을 뽑기 전에 한옥 분류와 이름을 우선했다. 업종과 산책 목적을 구분하지 않아 한 글자 상호가 앞에 올 수 있었다. Spring과 Python의 기본 응답은 각각 첫 세 곳으로 잘랐다. HttpAiProposalClient는 기존 응답에서 순서와 결과 유형만 읽었기 때문에 저장된 degradedReason이 비어 있어도 기본 응답 가능성을 배제할 수 없다.

PostgreSQL에 카페 13곳, 서울 가옥과 한옥마을, 전주한옥마을, 궁궐, 숙소를 넣은 회귀 시험에서 한옥마을과 가옥만 순서대로 남았다. 마을 지정 시 한 곳, 카페 지정 시 최대 12건이었다. 지역 판별과 SQL은 분리해 시험했다. 기본 응답은 1~5곳을 명시하면 그 수를 따르고 모자라는 경우 개수를 표시한다. 모델이 고른 결과는 임의로 늘리지 않는다.

[백엔드 변경 #1092](https://github.com/YRootLab/OnMaru-backend/pull/1092) · [AI 릴리스 #220](https://github.com/YRootLab/onmaru-ai-engine/pull/220)
