# Improvements

Untriaged ideas captured during work. Triage each item into a local note, an existing Issue, a new Issue, or a verified completion.

## Inbox

- [ ] AI 엔진의 단계 이벤트를 현재 private REST 기반 통신으로 Spring에 전달한 뒤, Spring↔FastAPI 통신을 벤치마킹해 gRPC 양방향 스트리밍 도입 여부를 결정한다.
  - Context: 계획 승인 왕복과 단계별 상태 전달을 함께 측정한다. p50/p95 지연, 첫 상태 도착 시간, 동시 run당 메모리·연결 수, 실패·취소·재연결 복잡도와 운영 비용을 비교한다. 전환하더라도 브라우저 경계는 SSE와 확정 snapshot을 유지한다.
  - Suggested labels: needs-triage, area:adapter
  - Issue: none

## Needs triage: #152 대화 seam 조사에서 확인한 순서 참조 차이
- 공개 합성 질문 '두 번째 곳 설명'은 ReferenceResolver에서 두 번째 result를 해석하지만 현재 QueryPlanner 전체 경로는 AMBIGUOUS_TARGET clarification을 반환한다. '2번째 곳 설명'은 EXPLAIN을 생성한다.
- 평가 seam은 실패/미지원 턴을 확정 target/답변으로 승격하지 않는 회귀와 한계 기록만 추가한다. Production query policy는 이번 부분 범위 밖이며 기존 #129(닫힘)/#152와 대조해 후속 triage가 필요하다.

## #152 연결: 검토 fact가 없는 Tier B의 SQL/transaction 실패

- 공개 A2 전체 strict 실행에서 97개 DB retrieval 시도의 최종 generationError가
  `InFailedSqlTransaction`이었다. `src/onmaru_ai/retrieval/evidence.py`의 raw-span
  fallback은 `ai.chunks`에 없는 `c.place_id`를 WHERE/JOIN 비교에 사용하며 예외를
  삼킨 뒤 동일 transaction에서 후속 source/fact SQL을 실행한다.
- 원인 추정은 production SQL과 원본 migration001의 column 대조 및 실제
  aborted-transaction 관측에 기반한다. 공개 원문/검토 fact가 부족하다는 사유와
  분리하여 production 회귀로 재현하고 올바른 document/place join 및 transaction
  처리를 검증해야 한다. 이번 승인된 공개 A2 evaluator 범위에서는 수정하지 않았다.
- Disposition: 기존 Issue 연결 — https://github.com/YRootLab/onmaru-ai-engine/issues/152
  (OPEN); 증거는 `evals/reports/public-a2-offline-coverage.md`.

## Resolved
