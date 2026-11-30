# #152 opt-in 실제 대화 runtime

승인된 /tmp/onmaru152-turn-delivery.md의 다음 최소계획 1~7을 적용한다.
기준 develop29c515c. AI 열린 PR 없음/#152 OPEN담당없음, BE893 OPEN담당없음,
BE 열린 PR903을 다시 확인했다. 새 branch feature/152-validated-dialog-state.

변경 파일: 별도 eval dialog_runtime.py/closed scenario·report model, E2E run_turn의
추천 operation 사전 차단 경계, public multi-turn fixture/cassette, unit/strict tests,
README/계획/handoff. Legacy DialogRunner/CLI 기본 동작과 BE/query policy는 보존한다.

정책과 AC:
1. 초기 context는 비운다. Expected는 실제 실행 후 판정만 하며 mismatch가 이후 실행
   입력/진행/상태에 영향을 주지 않는다. Assistant/contextState 입력은 schema로 거부한다.
2. Passed+grounded이며 실제 생성한 ValidatedProposal만 lastResults/shownIds로 승격한다.
   NeedState/recentTurns는 실제 planner 관측과 실제 결과에서만 구성한다. 원문 대화는
   recentTurns에 넣지 않는다. Failed/ambiguous/unsupported 턴은 장소를 승격하지 않는다.
3. Trusted 격리 factory가 턴마다 snapshot/typed versions/runtime을 제공한다. 실제 DB
   추천→다른곳 추천을 PLAYBACK_ONLY로 실행하고 첫 실제 결과가 둘째 제외 맥락이 된다.
4. EXPLAIN/COMPARE/clarification은 명시 PLAN_ONLY이며 생성 결과/grounding 분모와 분리.
   Unsupported operation의 GENERATE 요청은 loader/provider 전에 실패한다.
5. Production ReferenceResolver가 topic shift를 감지하면 active needState/lastResults/
   shownIds를 비운다. 성공한 이전 audit recentTurns는 보존하지만 참조/권한 입력으로
   승격하지 않는다. 새 topic 실패 후 낡은 장소가 다시 확정 참조되지 않도록 검증한다.
   고정 authority/allowlist/excluded는 topic reset과 무관하게 매 턴 그대로 유지한다.
6. 턴 간 snapshot 버전이 바뀌면 active context를 폐기하고 명시 실패한다. 새 권한/
   철회 watermark를 확인하지 않은 과거 확정 상태로 실행을 이어가지 않는다.
7. Eval turn/clarify safety bound 초과는 failed/exit_code=1. Production round=1/BE894
   지원을 완료한 것으로 간주하지 않는다. Library report exit_code를 제공하고 기존
   CLI에 DB 설정을 열지 않는다; 별도 CLI scenario 연결 여부는 명확히 구분한다.

실제 public bundle/fact importer/DB adapter/router/Generator 재생, 예상답·점수·plan
치환 금지, fixed vector의 모델품질 한계, live0/회귀/full/strict/필수CI를 검증한다.
한국어 부분 PR 및 외부리뷰 후 merge전보고. #152 OPEN, live/전체corpus/secret 및
BE staging 미완료 유지. 새 외부 DSN/model/secret/live fallback/운영배포 금지.
