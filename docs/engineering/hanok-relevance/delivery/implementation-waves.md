# 구현과 복구

| 단계 | 의존 | 요구 | 경계 | 통과 조건 |
|---|---|---|---|---|
| WAVE-1 | 없음 | REQ-01 | query/dictionary.py · query/planner.py | 서울 코드 kr-11이 두 표현과 모델 누락 실험에서 유지된다. |
| WAVE-2 | WAVE-1 | REQ-02 | query/interpretation.py · retrieval/hybrid.py | 서울 한옥마을 후보에 세 마을이 포함되고 전주한옥마을과 일반 궁궐은 빠진다. |
| WAVE-3 | WAVE-2 | REQ-03 | composition.py · 운영 여정 응답 | 서로 다른 카드와 출처를 대조한다. 근거 없는 우천 적합성이나 혼잡 단정은 실패다. |

각 단계는 contracts/api-and-data-contracts.md를 따른다. PR 검증 후 master 이미지의 digest를 사용한다. 타지역 혼입이나 인증 장애가 재현되면 확장을 중단하고 이전 검증 이미지 복구를 검토한다.
