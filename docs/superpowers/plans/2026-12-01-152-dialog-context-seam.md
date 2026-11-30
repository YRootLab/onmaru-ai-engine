# #152 실제 대화 맥락 평가를 위한 첫 번째 부분 PR

기준 develop7b024d7. BE904는 46181c04로 병합, #892 CLOSED, BE894/896 OPEN을
직접 확인했고 AI 열린 외부 PR/담당은 없었다. BE893 별도 운영진단과 파일 충돌 없음.

전체 승인 계획은 실제 이전 validated proposal/실제 planner 관측으로만 typed context를
만들어 초기 추천→다른 곳 추천 DB/cassette 실행을 연결하는 것이다. Expected/assistant
fixture는 실행 맥락으로 사용하지 않는다. EXPLAIN/COMPARE/주제전환/clarification은
plan-only로 구분하고 ANSWERED/grounded로 승격하지 않는다. 안전 bound와 production
clarification loop를 구분하며 BE/query policy 및 외부 live/DB/secret은 수정하지 않는다.

범위가 커질 경우 context seam과 통합을 나눌 수 있다는 coordinator 승인에 따라,
첫 PR은 아래 AC만 충족한다.

1. E2ERunner.observe_plan은 typed ConversationContext를 실제 SafeQueryRequest에
   직렬화하고 production QueryPlanner/ReferenceResolver 및 validate_plan을 실행한다.
   반환 TurnPlanObservation은 PLAN_ONLY/grounded=False이며 실행 결과 타입과 다르다.
2. run_turn은 같은 typed context를 실제 승인/loader/Generator 재생까지 전달한다.
   기존 run_case/CLI/기본 offline behavior는 유지한다. 실제 planner 관측만 반환한다.
3. 격리 DB의 이전 실제 validated proposal에서 장소 목록을 만들어 다시 실행하고,
   다음 참조 턴의 EXPLAIN 계획을 관측한다. 계획이 생성 답변인 것처럼 표시하지 않는다.
4. 실제 참조/모호 참조/권한·제외 제한/기대답 변조/원본 맥락 비변경/network0,
   기존 source/span/철회/무기록 회귀 및 full/strict/필수 CI를 확인한다.

DialogRunner 상태 builder, 초기추천→다른곳추천 자동 시나리오, 주제전환의 저장 상태
유지/삭제 정책, turn/clarify safety bound와 report/CLI 통합은 다음 부분 PR에 남긴다.
Production planner는 현재 clarification round=1이며 한국어 '두 번째'가 resolver와 달리
전체 planner에서는 clarify되는 동작도 발견했다. 정책 변경 없이 한계를 관측/기록한다.
Dialog AC 전체, live-nightly/전체corpus/secret/BE staging은 미완료, #152 OPEN 유지.

변경은 eval e2e.py/context unit test/strict test와 문서·계획·handoff에 한정한다.
검증 후 한국어 부분 PR/외부리뷰를 요청하고 merge 전 보고한다. 운영배포 금지.
