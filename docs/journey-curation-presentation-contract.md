# Journey 큐레이션 프레젠테이션 계약

AI-engine은 장소의 사진 URL이나 외부 검색 결과를 생성하지 않는다. 모델이 반환하는 설명은 검증된 `evidenceRefs`에만 연결되며, Spring이 장소별 이미지·공식 링크를 보강한 뒤 FE에 전달한다.

장소별 설명은 다음 순서로 사용한다.

- `whyRecommended`: 사용자의 조건과 확인된 장소 사실이 만나는 이유
- `visitTips`: 사용자가 현장에서 관찰하거나 경험할 수 있는 구체적인 포인트
- `hanokHighlights`: 건축·역사적 특징. 반드시 근거가 있는 경우에만 사용
- `bestFor`: 추천 대상과 그 이유. 실시간 혼잡도나 운영 여부는 추측하지 않음
- `experienceMoments`: 방문자가 현장에서 관찰하거나 경험할 수 있는 장면. 장소 사실에 근거해 1~3개만 작성
- `practicalTips`: 운영 시간·동선·예절처럼 확인된 사실에 기반한 방문 팁. 확인되지 않은 추측은 `unknowns`로 보냄
- `nearbySuggestions`: 함께 살펴볼 만한 인접 장소. 단순 나열이 아니라 현재 장소와의 관계를 설명할 수 있는 근거가 있어야 함

`whyRecommended`, `visitTips`, `experienceMoments`, `practicalTips`, `nearbySuggestions`, `hanokHighlights`, `reviewSummary`의 모든 문장은 최소 하나의 허용된 `evidenceRef`를 가져야 한다. 근거가 부족하면 문장을 완화해 채우지 말고 `INSUFFICIENT_EVIDENCE` 또는 `unknowns`로 보낸다. 동일한 근거를 추천 이유와 경험 포인트에서 반복하지 않으며, FE는 각 블록을 별도 컴포넌트로 렌더링한다.

서술은 `선정 이유 → 현장에서 경험할 장면 → 방문 전에 알아둘 점 → 주변에서 이어갈 장소`의 순서로 구성한다. 각 장소는 짧은 표어만 나열하지 않고, 사용자의 요청과 확인된 사실이 어떻게 연결되는지 한 문단으로 설명한다. 다만 운영 여부·혼잡도·현재 행사처럼 변동성이 큰 정보는 최신 근거가 없으면 단정하지 않는다.

이미지 계약은 AI 응답에 포함하지 않는다.

```text
AI: placeId + text blocks + evidenceRefs
Spring: canonical place + imageSet + referenceLinks
FE: conversation + gallery + evidence rail
```
