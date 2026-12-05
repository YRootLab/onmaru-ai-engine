# 지능형 여행 큐레이션 아키텍처 감사와 제안

- 기준: 2026-12-06, AI Engine `6a885f7`, Spring BE `ca448eb5`, FE `origin/master` `696c7092`.
- 작업 Issue: [AI #196](https://github.com/YRootLab/onmaru-ai-engine/issues/196).
- 범위: 코드와 계약 감사 및 설계. 런타임 코드는 수정하지 않았다. AI [#195](https://github.com/YRootLab/onmaru-ai-engine/pull/195), BE [#971](https://github.com/YRootLab/OnMaru-backend/pull/971), FE [#517](https://github.com/YRootLab/OnMaru-Frontend/pull/517)은 이 감사 시점에 병합되지 않은 작업이다.
- 표기: **VERIFIED** 코드/공식 문서 확인, **INFERRED** 코드에 근거한 해석, **PROPOSED** 제안, **MEASUREMENT REQUIRED** 실측 필요, **UNKNOWN** 미확인, **IMPLEMENTED** 이번 개정에서 구현됨.
- 개정(2026-12-06): 초판은 설계만 다뤘다. 개정판은 0장(기존 답변이 짧았던 이유)과 21장(구현 반영 내역)을 추가하고, 3장 원인표에 FE·프롬프트 원인을 보강했다. 런타임 변경은 AI `feature/196-rich-curation`, BE `feature/ai196-rich-curation` 로컬 브랜치에 있다.

## 0. 기존 답변은 왜 짧고 얕았나

같은 장소 "앙니드 공이안"을 두고 현재 답변은 "조용한 골목의 프라이빗한 휴식"이라는 제목, 한 문장 소개, 한 문장 포인트로 끝났다. 목표로 한 답변은 질문("관광보다 머무는 시간")에 직접 답하는 도입, 공간 구성의 의미를 풀어 쓴 문단, "이곳에서 즐겨볼 만한 경험" 목록, "예약 전에 알아두면 좋은 점"까지 담고 있다. 이 차이는 모델 성능 문제가 아니라 파이프라인이 짧은 답을 만들도록 짜여 있었기 때문에 생겼다. **VERIFIED** 원인은 다섯 겹이다.

첫째, 프롬프트가 지식의 범위를 "제공된 장소 자료에 있는 내용만"으로 묶었다. 받는 자료는 이름·주소·한 줄짜리 catalog 소개·추천 근거 한 개 정도였다. 그래서 모델은 경복궁 옆 화동이라는 동네의 맥락, 한옥 공간 구성의 의미, 온돌과 대청에서 보내는 시간처럼 잘 알고 있고 바뀌지도 않는 지식조차 쓰지 못했다. 할루시네이션을 막으려던 규칙이 결과적으로 깊이 자체를 막았다.

둘째, 리서치 단계가 없었다. 네이버 블로그 검색은 생성과 병렬로 돌기만 하고 결과는 링크로만 붙었다. 모델 입력에는 들어가지 않았다. 이 구조를 바꿔 스니펫을 모델에 넣는 방법은 NAVER Search API 약관(2.3, AI 입력 금지) 때문에 쓸 수 없다. 결국 "LLM이 조사한다"는 경로가 아예 없었다.

셋째, 입력과 출력을 이중으로 잘랐다. Spring은 소개를 4,000자까지 보내는데 AI는 다시 1,500자와 근거 4개로 줄였다. 출력은 `storyParagraphs`를 2문단·문단당 500자로, `whyForYou`를 400자로, `closing`을 600자로 잘랐다. 프롬프트도 "근거가 부족하면 빈 배열"을 지시해서, 자료가 얇은 장소는 이야기 문단이 통째로 비었다.

넷째, FE가 이미 그릴 준비가 된 필드를 AI가 만들지 않았다. FE `JourneyStoryResult`는 `narrative`(이 장소에서 경험하는 것), `experienceMoments`(걸으며 발견할 장면), `practicalTips`(방문 전에 알아둘 점), `nearbySuggestions`(함께 살펴보면 좋은 곳)를 렌더링한다. 하지만 AI 응답 스키마에 이 필드가 없었고 sanitizer도 버렸다. 목표 화면의 "즐겨볼 만한 경험"과 "예약 전 확인할 점" 섹션이 비어 있던 직접적인 이유다.

다섯째, 다섯 곳을 한 번의 호출로 한 번에 썼다. 출력 토큰 4,096개를 다섯 장소와 도입·맺음말이 나눠 썼기 때문에, 길게 쓰라고 하더라도 장소당 쓸 수 있는 분량에 물리적 한계가 있었다. 한 장소에서 생성이 실패하면 전체가 비었다.

정리하면 기존 코드는 경계 설계(승인 placeId만 허용, untrusted-data 격리, 스키마 강제, 실패 시 보드 유지)가 견고했다. 문제는 "틀린 말을 하지 않는다"는 목표가 "풍부하게 답한다"는 제품 목표보다 지나치게 앞서 있었다는 점이다. 개정 구현은 경계를 그대로 두고 지식 범위, 리서치, 분량, 호출 구조만 바꿨다(21장).

## 1. Executive Summary

**VERIFIED** 검색과 장소 승인에는 이미 Query Planner, closed tool registry, hybrid retrieval, reranking, EvidenceSet 검증, Spring의 승인 경계가 있다. 별도 큐레이션 경로는 승인된 장소의 이름·주소·요약·추천 이유만 받아 새 Gemini 호출을 하고, 앞 단계의 EvidenceSet·출처·신뢰도·질문별 충족 여부를 받지 않는다. 네이버 블로그 검색은 생성 호출과 병렬로 수행되어 사용자에게 링크/스니펫으로 전달될 뿐 서술 근거가 아니다. 현행 `docs/journey-curation-presentation-contract.md`의 `evidenceRefs`·세부 블록 약속은 실제 큐레이션 응답 스키마와 다르다.

**PROPOSED** 가장 작은 유효 변경은 (1) 승인 장소의 허용 근거를 run 단위로 전달, (2) 질문별 필요한 사실을 규칙으로 평가, (3) 부족한 항목만 합법적·신뢰 가능한 출처에서 제한적으로 보강, (4) 사실/후기/추론/제안을 구분한 문장을 만들고 주장별 근거를 검증하는 것이다. 첫 출시는 기존 응답 필드를 유지하고 선택적 근거·콘텐츠 필드를 추가한다. 완전 자율 에이전트나 새 벡터 DB는 보류한다.

**VERIFIED — 외부 사용 제약** [NAVER 검색 API 이용약관](https://developers.naver.com/products/terms/)은 검색 API 데이터의 AI 입력 및 AI 결과 생성 사용을 금지한다(2.3). 현재 블로그 스니펫을 LLM에 공급하는 안은 채택할 수 없다. 독립된 검색 결과 표시도 해당 약관의 독립·무가공 노출, 출처·원문 링크, 저장 조건에 맞아야 한다. 현행 `_blog_reviews`의 스니펫 정제·큐레이션 결과에 결합하는 방식은 2.2 준수 여부를 별도로 검토해야 한다. Google Search Grounding은 이미 다른 기능에 adapter 코드가 있지만 [Grounding 조건](https://aistudio.google.com/docs/terms#grounding-with-google-search)의 출처 표시·재사용·캐시 제약을 충족하는 제품 경로로 별도 검토해야 한다.

## 2. AS-IS Architecture

**VERIFIED** `src/onmaru_ai/main.py`가 `install_plan_execute`와 `install_curation`을 별개 endpoint로 설치한다. `api/plan_execute.py`는 계획 생성, Spring 승인 계획 실행, 버전/trace/grant 검증을 한다. `query/planner.py`는 로컬 catalog와 해석기 및 LLM parser로 검색 모드를 정한다. `retrieval/tools/registry.py`는 `resolve_place`, `search_places`, `similar_places`, `nearby`, `get_place_facts`의 닫힌 다섯 도구를 둔다. `retrieval/hybrid.py`는 lexical/dense 결과를 결합하고, `retrieval/rerank.py`는 점수를 재정렬한다. `retrieval/evidence.py`는 기본 최대 12개, 장소별 최대 2개 근거를 선택한다.

**VERIFIED** Spring `ExplorationCurationController`는 완료·최신 run과 소유권을 검사한 뒤 board를 다시 hydrate하고 `placesFrom`으로 최대 5곳을 만들어 `/internal/v1/journey/curate`에 POST한다. 이 호출은 기존 run SSE 완료 뒤 FE가 별도 GET으로 시작한다. Spring 요청 제한 25초, AI Gemini 요청 20초다. 두 서비스는 성공 결과를 runId 키의 프로세스 메모리에 최대 500개 저장한다.

**INFERRED** 검색/검증 경로와 프레젠테이션 경로가 의도적으로 분리돼 장소 변경 위험은 낮지만, 풍부한 근거의 provenance가 보드 요약 문자열로 압축되면서 큐레이션 품질이 손실된다.

## 3. 실제 코드 기반 Root Cause Analysis

| 원인 | 상태 및 증거 | 영향 |
|---|---|---|
| 근거 전달 손실 | **VERIFIED** Spring `ExplorationCurationController.placesFrom`은 `summary`·`reasons`만 보낸다. `EvidenceSet`, source ID, 문서 날짜, confidence가 없다. | 모델이 출처별 사실·후기·추론을 구분하지 못함 |
| 입력 재절단 | **VERIFIED** `api/curation.py::_generate`는 summary 1,500자, reasons 4개로 줄인다. **IMPLEMENTED** 절단 제거(Spring이 보낸 4,000자·근거 전부 전달) | 자세한 설명이 있더라도 일부 누락 |
| 출력 정형화 | **VERIFIED** 프롬프트가 모든 장소에 title/tags/why/highlight/bestFor를 요구하고 sanitizer가 본문 2문단·문단당 500자로 자른다. **IMPLEMENTED** 서술 필드 길이·문단 수 제한 제거, 칩형 필드(제목 40자·태그 3개)만 유지 | 반복과 얕은 서술 유도 |
| 추가 검색의 비연결 | **VERIFIED** `_generate`와 `_blog_reviews`는 `asyncio.gather`로 병렬이며 reviews는 결과에만 부착된다. **IMPLEMENTED** 네이버 결과는 표시 전용으로 유지하고, 리서치는 선택적 Google Search grounding으로 분리 | 검색이 생성 품질에 기여하지 않음. 단, 약관상 네이버 결과를 AI 입력으로 연결해서도 안 됨 |
| 충분성 평가 부재 | **VERIFIED** curation endpoint에는 질문별 필요한 근거 평가나 재탐색 분기가 없다. 검색 단계에는 별도 근거 선택/검증이 존재한다. | “조용함”의 근거가 없는데 주소/시설만으로 추천 가능 |
| 주장 검증 부재 | **VERIFIED** `_sanitize`는 place ID 중복·허용 집합, 길이, URL/markup만 검사한다. 문장과 evidence의 의미적 일치는 검사하지 않는다. | 인용이 없는 생성 사실이 통과 가능 |
| BE 상세정보 축약 | **VERIFIED** `ExplorationSnapshotHydrator`는 canonical description을 board summary로 옮기고 highlights는 옮기지 않는다. `TourApiFallbackPlaceDetailStore`는 기존 상세/이미지 조합에 따라 API 상세 재조회가 생략될 수 있다. | 보유 정보가 LLM까지 도달하지 않을 수 있음 |
| FE 노출 손실 | **VERIFIED** FE `JourneyStoryResult`는 curation 성공 시 짧은 정형 필드를 우선 렌더링하고 긴 원문은 별도 펼침 동작에 있다. 순차 노출은 클라이언트 타이머이며 장소별 서버 스트리밍이 아니다. | 생성량과 별개로 화면이 빈약해 보일 수 있음 |
| 지식 범위 과잉 제한 | **VERIFIED** 프롬프트 1번 규칙이 "제공된 장소 자료에 있는 내용만 사용"을 요구해 안정적인 역사·건축·동네 지식까지 금지했다. **IMPLEMENTED** 안정 지식 허용·동적 사실 금지로 분리 | 자료가 얇으면 서술도 얇아짐 |
| FE 렌더 필드 미생성 | **VERIFIED** FE는 `narrative`·`experienceMoments`·`practicalTips`·`nearbySuggestions`를 렌더링하지만 AI 스키마/ sanitizer에 없었다. **IMPLEMENTED** 스키마·sanitizer에 추가 | 경험·방문 전 확인 섹션이 항상 비어 있음 |
| 단일 호출 구조 | **VERIFIED** 5곳+도입/맺음을 출력 4,096 토큰 한 호출로 생성. **IMPLEMENTED** 장소별 병렬 호출 + 도입/맺음 별도 호출 | 장소당 분량 상한, 부분 실패가 전체 실패로 번짐 |
| 문서/구현 불일치 | **VERIFIED** presentation contract는 `whyRecommended`, `visitTips`, `experienceMoments`, `evidenceRefs`를 필수처럼 기술하지만 실제 응답은 `whyForYou`, `highlight`, `editorialLead`, `storyParagraphs` 중심이고 `evidenceRefs`가 없다. | 계약을 믿고 FE/BE를 구현하면 오류 발생 |

**MEASUREMENT REQUIRED** 각 원인의 실제 기여도는 동일한 질문·장소 집합의 입력/출력 샘플과 단계별 trace로 측정해야 한다. 길이 제한만 풀어도 품질이 좋아진다는 가정은 검증되지 않았다.

## 4. 현재 데이터 흐름 및 책임 경계

**VERIFIED** FE는 Spring에 run 생성/이벤트 구독을 하고, Spring은 plan→승인→execute를 AI와 교환한 후 보드를 저장한다. AI의 검색 근거는 실행 artifact에서 검증되지만, Spring의 curation 요청은 hydrate된 board의 단순 필드로 다시 구성된다. Spring은 사용자/권한/확정 장소 및 이미지의 소유자이고 AI는 계획/검색 및 서술의 소유자다. FE는 진행상태와 보드·큐레이션을 표시한다.

**PROPOSED** Spring이 run/장소 승인을 계속 소유한다. AI가 확정 장소 외 후보를 넣을 수 없게 한다. 검색 근거를 최소한의 provenance와 함께 전달·재조회할 수 있는 run-scoped `CurationEvidenceBundle`을 정의한다. 장소 이미지와 공식 URL은 Spring canonical 데이터로 유지한다.

## 5. Architecture Alternatives

상대평가: 높음/중간/낮음. 아래 평가는 **PROPOSED**이며 실측이 아니다.

| 대안 | 품질·개인화 | 정확성/테스트 | 지연·비용 | 복잡성·장애격리 | 재사용·종속성 | 판단 |
|---|---|---|---|---|---|---|
| A. 기존 RAG + 확정 뒤 Context 개선 | 중간→높음 | 높음 | 낮음 | 낮음, 좋음 | 높음/낮음 | 즉시 시작 |
| B. 질문별 Adaptive 보강 | 높음 | 높음(검증 조건) | 중간 | 중간, 좋음 | 높음/중간 | 목표 구조 |
| C. Corrective 검색 | 중간→높음 | 높음 | 중간→높음 | 중간 | 중간 | 출처 충돌/누락이 측정될 때 |
| D. Agentic 도구 탐색 | 잠재적으로 높음 | 통제 난도 높음 | 높음 | 높음 | 낮음/중간 | 아직 근거 부족 |
| E. Provider 검색 grounding | 잠재적으로 높음 | 인용 검증 필요 | 변동 | 중간 | 낮음/높음 | 별도 실험·약관 검토 |

**PROPOSED** A를 먼저 만들고 B로 확장한다. C는 특정 실패 유형의 교정 루프로 제한한다. D는 A/B 평가에서 품질 병목이 확인될 때만 검토한다. E는 도구가 이미 일부 존재하지만 서비스 계약과 약관 준수 검증 전까지 curation 기본 경로로 채택하지 않는다. 새 인프라 도입은 보류한다.

## 6. Recommended TO-BE Architecture

**PROPOSED** `QueryIntent → approved places → question-specific evidence needs → evidence bundle → conditional enrichment → entity/source verification → context builder → grounded narrative → claim validation → Spring projection → FE` 순서다. 초기에는 결정론적 규칙으로 needs를 뽑는다. 예: `조용한`은 숙소 독립성·환경·후기 출처; `부모님`은 접근성·계단·휴식 정보. 없음은 부정 사실이 아니다. 충분성은 relevance, coverage, reliability, freshness, consistency, entity confidence의 독립 필드로 기록하고 단일 점수로 숨기지 않는다.

**PROPOSED** 외부 보강 순서는 기존 허용 corpus/DB → TourAPI 상세 → 공식 장소/공공기관·문화유산 자료 → 이용 조건이 허용하는 별도 웹 검색이다. 결과가 없으면 보유 근거로 안전하게 답하고 미확인을 짧게 알린다. `max 2`개 장소별 조회, 요청당 최대 1회 보강 라운드, 전체 curation deadline과 per-source timeout, 동시성 상한은 초기 제안값이며 부하 테스트로 조정한다. 특정 장소의 사실 부족이 전체 5곳 실패를 만들지 않게 한다.

**PROPOSED** LLM은 사실을 채워 넣는 것이 아니라 근거를 해석한다. 거실·정원이 확인됐다면 “머무는 시간을 중시하는 사람에게 적합할 수 있다”는 추론을 허용한다. 실제 정숙성, 예약 가능, 소요시간은 해당 최신 근거 없이는 단정하지 않는다.

## 7. Sequence Diagram

```mermaid
sequenceDiagram
    participant U as 사용자/FE
    participant B as Spring
    participant A as AI Engine
    participant S as 허용된 근거 소스
    U->>B: 질문·run 시작
    B->>A: plan(query, context)
    A-->>B: 계획 제안
    B->>B: 권한·장소·제약 승인
    B->>A: execute(approved plan)
    A-->>B: 장소 후보·EvidenceSet
    B->>B: 승인 장소 확정·보드 저장
    B-->>U: 기존 SSE 보드/완료
    U->>B: curation GET(runId)
    B->>A: 승인 장소 + run-scoped 근거 묶음
    A->>A: 질문별 근거 충분성 평가
    opt 필요한 사실만 부족
      A->>S: 제한된 상세/공식 근거 조회
      S-->>A: 자료·출처·시점
      A->>A: 동일 장소/권리/신선도 검증
    end
    A->>A: Context 구성·서술 생성·주장 검증
    A-->>B: 검증된 서술 + 근거/미확인
    B->>B: placeId·권한·스키마 재검증
    B-->>U: 기존 응답 + 선택적 새 필드
```

**VERIFIED/PROPOSED 구분** `opt` 이하 보강·주장 검증 및 새 필드는 제안이다. 앞의 plan/execute, Spring 승인, 별도 curation GET은 현행이다.

## 8. Component Diagram

```mermaid
flowchart LR
    FE[FE Journey] --> BE[Spring Exploration API]
    BE --> PE[AI plan/execute]
    PE --> R[기존 Query Planner · Retrieval · Evidence]
    BE --> C[AI Curation]
    C --> N[질문별 Evidence Needs]
    N --> E[조건부 Enrichment Adapter]
    E --> X[허용된 TourAPI · 공식/공공 자료]
    N --> CB[Context Builder]
    E --> CB
    CB --> G[LLM Narrative]
    G --> V[Claim Grounding Validator]
    V --> BE
```

**PROPOSED** `N/E/CB/V`는 AI Engine 내부 모듈이다. 별도 서비스가 아니다. 기존 Spring의 권한·canonical place·이미지 경계는 유지한다.

## 9. Evidence Data Model

**PROPOSED** 기존 `EvidenceSet`을 무조건 변경하지 않고 큐레이션 전용 투영을 추가한다. 최소 객체: `evidenceId`, `placeId`, `sourceId`, `sourceKind`(catalog/TourAPI/official/public/review), `sourceUrl`(허용 시), `sourceTitle`, `retrievedAt`, `publishedAt?`, `expiresAt?`, `entityMatch`(name/address/category/region), `claimText`, `claimKind`(FACT/REPORTED_EXPERIENCE), `reliability`, `licensePolicy`, `allowedUse`, `status`(accepted/rejected/revoked), `rejectionReason?`. 생성 결과는 문장/블록별 `claimType`, `evidenceRefs`, `uncertainty`를 갖는다.

**PROPOSED** ID만으로 근거를 인정하지 않는다. `placeId`·실제 문장 의미·출처 허용 범위가 모두 일치해야 한다. `GroundedInference`는 확인된 사실의 참조와 추론 관계를 함께 기록한다. 문서 원문은 별도 보관 정책으로 관리하고, 사용자에게는 안전한 짧은 인용/링크만 노출한다. 검색 결과의 악성 지시는 데이터로 취급하고 prompt instruction으로 승격하지 않는다.

## 10. Context Engineering Strategy

**PROPOSED** Context Builder는 질문 슬롯, 확정 장소, 사실/후기, 출처, 충돌, 미확인을 섹션별 JSON으로 구성한다. 동일 사실은 중복 제거하고 질문 관련성·출처 신뢰·최신성 순서로 고른다. 장소당 `max chars` 하나만으로 자르지 말고 질문별 필수 근거를 예약한다. 소개가 4,000자여도 “조용함”에 관한 정보가 없으면 부족하다고 판정한다. 이전 검색의 `EvidenceSet`는 허용 ID와 provenance를 그대로 재사용하되 Spring에서 현재 공개/철회 상태를 다시 검사한다.

**PROPOSED** 생성 프롬프트는 모든 장소에 동일한 문단 수를 강제하지 않는다. 장소별 가장 유용한 차이, 경험, 실제 판단 포인트를 선택한다. 비교가 요청되면 장소 간 트레이드오프를 추가한다. 출처가 빈약하면 짧게 쓰고 확인할 점을 제시한다. LLM이 외부 검색을 직접 실행하는 대신 첫 단계는 결정론적 source adapter를 이용한다.

## 11. Grounding and Inference Policy

| 분류 | 생성 규칙 | 예시 |
|---|---|---|
| Verified Fact | 허용된 출처가 해당 장소와 사실을 직접 뒷받침 | 정원·온돌룸 보유 |
| Reported Experience | 검증된 후기/조사 원문이 있고 주관성 표기 | “일부 방문자는 골목이 인상적이라고 적었다” |
| Grounded Inference | 확인 사실로부터 합리적 추천, 해석임을 표현 | 정원이 있으므로 머무는 여행에 어울릴 수 있음 |
| Suggested Experience | 가능한 관찰·계획 제안. 예약 상품처럼 단정 금지 | 정원에서 천천히 쉬는 시간을 계획해 보세요 |
| Unknown | 근거 미비 또는 충돌을 간결하게 밝힘 | 현재 소음 수준 확인 필요 |

**PROPOSED** 최종 validator는 승인 placeId, 금지 동적 사실(가격·영업시간·예약), 출처/문장 의미 일치, 상충 근거, 반복을 검사한다. 의미 검사는 규칙 기반 사실 필터와 필요한 경우 작은 검증 모델을 결합할 수 있으나, 자동 모델 검증은 완전한 사실 보증이 아니다. 실패 블록만 삭제/재생성하고 기존 보드는 유지한다.

## 12. API Contract 및 FE Migration Strategy

**PROPOSED — Option A 우선** 기존 `intro`, `closing`, `places[].{placeId,rank,tasteTitle,vibeTags,whyForYou,highlight,bestFor,editorialLead,storyParagraphs}`와 `generated`/`reviews`를 유지한다. 내부 AI 요청에 `evidenceBundle`/`intentNeeds`를 선택적으로 추가하고, 응답에 `sourceRefs`, `unknowns`, `contentBlocks`를 선택적으로 추가한다. 구 FE는 기존 필드만 읽고, 신 FE는 허용 블록만 렌더링한다. `schemaVersion=journey-curation.v2` 또는 capability negotiation을 명시하고 unknown field 허용 여부를 양쪽 테스트한다.

**PROPOSED — Option B 점진 도입** `contentBlocks`는 `kind` enum(EDITORIAL/EXPERIENCE/CONTEXT/REVIEW_INSIGHT/PRACTICAL_TIP/COMPARISON/UNKNOWN), `text`, `items?`, `evidenceRefs`, `claimType`를 가진다. 자유 HTML/React는 금지한다. 모든 블록을 채우지 않는다. 기존 필드와 블록의 중복 노출을 막기 위해 FE는 유효한 블록이 있으면 그 블록을 우선, 없으면 구 필드로 fallback한다. Spring은 허용 블록 타입/길이/placeId/sourceRef를 검증한다. 구 필드 제거는 실제 FE 사용률 0과 버전 전환 후에만 검토한다.

**VERIFIED** 현재 presentation contract는 실제 응답과 불일치한다. 구현 첫 PR에서 계약 문서를 실제 스키마와 제안 버전으로 분리해 고쳐야 한다.

## 13. Streaming Strategy

**VERIFIED** 현재 run 이벤트는 SSE지만 curation은 완료 후 별도 동기 GET/POST다. FE의 단계별 등장은 타이머다. **PROPOSED** 첫 단계는 현행 SSE로 승인 장소·상태만 빠르게 보여주고 curation 별도 로딩 상태를 표시한다. 이후 필요하면 `curation.started`, `evidence.checked`, `place.ready`, `curation.complete` 같은 versioned SSE를 별도 endpoint 또는 기존 run event에 붙인다. `place.ready`는 claim 검증 후에만 보낸다. 진행 메시지는 실제 단계/계수에 기반해야 하며 임의의 “후보 22곳”을 만들지 않는다. 재연결을 위해 event ID와 마지막 상태 재조회가 필요하다.

**MEASUREMENT REQUIRED** 단계별 p50/p95, time-to-first-approved-place, enrichment hit rate를 측정한 뒤 streaming 도입을 결정한다. 소규모 응답에서는 스트리밍 복잡성이 이득을 못 줄 수 있다.

## 14. Caching Strategy

**VERIFIED** 양 서비스 curation 캐시는 프로세스 메모리 runId 기준 최대 500개이며 재시작 시 사라진다. **PROPOSED** 정적 장소 근거는 place+source revision 수준으로 재사용하고 역사/문화는 길게, 시설은 중간, 후기/운영정보는 짧게 TTL을 둔다. 사용자별 curation은 run·질문·근거 버전과 결합하고 개인정보 최소화, 삭제·철회 전파를 적용한다. 외부 소스의 저장 금지 조건이 우선한다. 기존 DB/캐시 인프라를 확인하기 전 Redis 등은 도입하지 않는다. 캐시 miss는 기존 RAG 답변으로 안전하게 내려간다.

## 15. Security and Reliability Strategy

**VERIFIED** AI 내부 curation에는 scope 검증이 있고 Spring은 run 권한/상태/최신성을 확인한다. 결과 텍스트는 길이·URL/태그 제거를 거치지만 주장 진실성 검증은 없다. **PROPOSED** 외부 문서는 untrusted data로 격리하고 지시문을 무시한다. URL 접근은 도메인 allowlist·SSRF 차단·redirect/크기/형식 제한을 적용한다. 동명이소/이전/폐업 후보는 이름+주소+지역+카테고리와 시점으로 판단하며 낮은 confidence는 서술 근거에서 제외한다. 자격증명/질문 원문/후기 전문은 일반 로그에 남기지 않는다. timeout·동시성·비용·재시도 상한, per-source fallback, 실패 유형별 메트릭을 둔다.

**VERIFIED — 사용권** NAVER Search API 데이터는 AI 입력·AI 생성에 사용하지 않는다. Google Search grounding은 별도 약관/표시/캐시 준수와 근거 metadata 검증 후 시험한다. TourAPI 및 Wikimedia도 각각 사용 조건과 저작자 표시를 확인한다. 출처 표시만으로 모든 자료의 AI 이용이 허용되는 것은 아니다.

## 16. Evaluation Framework

**VERIFIED** AI repo에는 `evals/` gold dev/sealed 데이터, `tests/evals`, `docs/ai-rag/quality`의 grounding/telemetry 설계가 있다. 현행 curation 품질을 동일 장소 집합으로 비교하는 평가가 연결됐는지는 **UNKNOWN**; 기존 test는 주로 계약/응답 형태를 확인한다.

**PROPOSED** 고정된 7개 대표 질문과 실패 사례(동명이소, 검색 장애/무결과, 공식·후기 충돌, 낡은 정보, 인젝션, 근거 부족, LLM timeout, 잘못된 evidence ID)를 동일한 확정 장소 집합으로 A/B 실행한다. 사람 평가 1~5점: 관련성, 근거 커버리지, 사실성, 인용 정확성, 정보 밀도, 개인화, 문장 품질, 장소 정합성, 의사결정 도움. 자동 검사는 placeId, sourceRef, stale dynamic fact, 반복, 비용/지연을 맡는다. 인용 정확성은 표본 사람이 원문 대조한다. 사용자 “마음에 드셨나요?” 피드백은 긍정률만 보지 말고 불만 이유(정보 부족/부정확/맞춤 부족/사진/속도)를 받아 run/버전별로 집계한다. 낮은 평점이 곧 프롬프트 원인이라는 추론은 금지한다.

## 17. Performance and Cost Trade-offs

**VERIFIED** 현행 AI curation 20초 timeout, Spring 25초 timeout, 별도 Naver 최대 4초/장소 병렬이다. **MEASUREMENT REQUIRED** 실제 p50/p95, Gemini 입력/출력 토큰, TourAPI 호출 수, 외부 검색 비용, cache hit, 사용자가 결과를 볼 때까지의 시간은 운영 trace에서 확인해야 한다. **PROPOSED** 비용 예산은 요청당 외부 검색 횟수·동시성·토큰 상한으로 둔다. 충분한 근거가 있으면 보강을 건너뛰고, 검색 병렬화는 source별 rate limit 안에서만 한다. 캐시와 짧은 context가 대기와 비용을 줄이지만 오래된 정보를 남길 수 있어 근거 유형별 TTL이 필요하다.

## 18. Incremental Implementation Roadmap

1. **PROPOSED Phase 0 — 계측·계약 정리:** 실제 응답 20~50건을 익명화 표본으로 수집, 단계별 지연·근거 전달 손실 측정. 잘못된 presentation 문서를 실제 스키마와 구분. 외부 자료 사용권 검토.
2. **PROPOSED Phase 1 — 기존 근거 활용:** 승인 EvidenceSet의 출처/본문 일부를 run-scoped bundle로 AI에 전달하고 Context Builder를 추가. 출력은 기존 필드 호환. 사실/추론 분리 및 반복 제거.
3. **PROPOSED Phase 2 — 조건부 보강:** 질문별 needs 규칙, TourAPI/공식·공공 출처 adapter, entity 검증, 예산/timeout/fallback, claim 검사. 네이버 Search API는 AI 입력에서 제외.
4. **PROPOSED Phase 3 — FE 풍부한 표현:** 검증된 선택적 contentBlocks, 출처/미확인 표기, 이미지 없는 장소의 자연스러운 텍스트 레이아웃. 기존 카드 fallback.
5. **PROPOSED Phase 4 — 점진 응답/평가:** p95에 따라 SSE 확장, 질문·장소 고정 A/B 및 피드백 계측. 운영 데이터에서 필요성이 입증되면 corrective/agentic 검색 검토.

각 단계는 BE/AI/FE 계약 테스트와 동일 run 응답 예제로 검증한다. 사용자 요청에 따라 이 문서는 설계만 포함하며 구현·배포 결정을 대신하지 않는다.

## 19. Architecture Decision Records

**PROPOSED ADR-1 — 승인 장소와 검색 검증 경계 유지.** 맥락: 현재 검증된 검색 파이프라인이 존재한다. 결정: curation은 장소 집합을 바꾸지 않고 승인 ID만 사용한다. 대안: LLM 자체 장소 검색/선택. 이유: 동일성·권한·평가 가능성을 보존한다. 검증 신호: 승인 집합 밖 placeId 0건.

**PROPOSED ADR-2 — 질문별 조건부 보강.** 결정: 결정론적 근거 충분성 규칙과 source adapter를 AI 내부 모듈로 둔다. 대안: 매번 전체 웹 검색/자율 에이전트. 이유: 비용/지연을 제한하면서 품질을 얻는다. 검증 신호: 부족 질문의 커버리지 개선, 충분 질문의 p95 유지.

**PROPOSED ADR-3 — 확장형 응답 계약.** 결정: 기존 필드를 유지하면서 근거와 선택적 semantic blocks를 추가한다. 대안: 전체 schema 교체/자유 HTML. 이유: FE migration 비용과 안전을 줄인다. 검증 신호: 구 FE 렌더링 무회귀, 신 FE 중복 0건.

**PROPOSED ADR-4 — 출처 사용권 우선.** 결정: NAVER Search API 데이터의 AI 사용을 배제하고, 허용 출처만 AI context에 넣는다. 대안: 스니펫을 LLM에 전달하고 링크만 표시. 이유: 현행 약관 충돌. 검증 신호: source adapter allowlist와 출처별 정책 테스트.

위 항목은 **승인된 ADR이 아닌 초안**이다. 장기 구조 결정이 확정되면 각 저장소의 `docs/decisions` 형식에 맞춰 별도 ADR로 승격한다.

## 20. 실제 변경이 필요한 파일 및 모듈 목록

| 저장소 | 파일/모듈 | 상태 | 변경 목적 |
|---|---|---|---|
| AI | `src/onmaru_ai/api/curation.py` | **VERIFIED** 존재 | 입력 계약·context·생성·검증 분리 |
| AI | `src/onmaru_ai/retrieval/evidence.py`, `retrieval/tools/registry.py` | **VERIFIED** 존재 | 근거 재사용 투영/동일성 및 provenance 연계. 기존 검색 로직은 유지 |
| AI | `src/onmaru_ai/query/planner.py`, `api/plan_execute.py` | **VERIFIED** 존재 | 승인 run과 질문 의도 연결, 주요 경계 보존 |
| AI | 새 `curation/{needs,enrichment,context,grounding}.py` | **PROPOSED** | 질문별 충분성·보강·컨텍스트·주장 검증 모듈 |
| AI | `src/onmaru_ai/providers/gemini/adapter.py`, `screenhanok/service.py` | **VERIFIED** 존재 | Google grounding 선례 참고. curation으로 무조건 재사용하지 않음 |
| AI | `docs/journey-curation-presentation-contract.md` | **VERIFIED** 불일치 | 현행/목표 계약 분리 |
| BE | `.../ExplorationCurationController.java`, `ExplorationSnapshotHydrator.java` | **VERIFIED** 존재 | 승인 evidence 전달, 상세정보/응답 검증 |
| BE | `.../PlaceDetailQueryService.java`, `.../TourApiFallbackPlaceDetailStore.java` | **VERIFIED** 존재 | 상세/공식 근거 및 신선도 확인 |
| FE | `src/features/journey-curator/api/journeyCurationApi.ts`, `presentation/JourneyStoryResult.tsx` | **VERIFIED** `origin/master`에 존재 | 버전·블록·출처·미확인, 우아한 fallback |
| FE | `src/features/journey-curator/presentation/JourneyChatInterface.tsx` | **VERIFIED** 존재 | run 완료와 curation 상태/향후 SSE 연결 |
| 공통 | 각 저장소 계약·통합 테스트 및 eval fixtures | **PROPOSED** | 동명이소/근거/스키마/상위호환 검증 |

## 감사의 한계와 다음 확인

- **UNKNOWN** 실제 운영 설정의 Naver 키 상태, Gemini 모델·요금, Google grounding curation 사용 허가, 외부 서비스 계약의 프로젝트별 특약.
- **UNKNOWN** 모든 추천 장소의 원본 corpus 품질 및 공식 출처 커버리지. 단일 서울 한옥 요청의 화면 관찰만으로 전체 품질을 일반화할 수 없다.
- **MEASUREMENT REQUIRED** BE hydrate·AI generation·FE rendering 각각의 유효 본문 길이, prompt token, p95, citation correctness, 유저 만족도.
- **VERIFIED** 이 감사는 코드 정적 분석과 공개 이용약관 확인이다. 운영 데이터에 대한 실측/재현 평가가 아니라는 한계가 있다.

## 21. 구현 반영 내역 (개정)

**IMPLEMENTED — AI `src/onmaru_ai/api/curation.py`.** 큐레이션 생성을 "도입/맺음 1회 + 장소별 1회"의 병렬 호출로 바꿨다. 장소별 호출은 사용자 질문과 그 장소 한 곳의 전체 자료를 받아, 질문 속 조건을 하나씩 짚으면서 깊이 있는 꼭지를 쓴다. 출력 토큰은 호출당 8,192개다. 한 장소가 실패해도 나머지 장소와 도입/맺음은 그대로 응답하고, 실패한 장소는 FE가 기존 보드 설명으로 대체한다.

지식 정책은 두 층으로 나눴다. 허용하는 것은 제공 자료, 그 장소에 대해 널리 확립된 안정적 사실(문화유산 지정, 건립 시기, 건축 양식), 동네·지역의 역사와 문화 맥락, 한옥 생활 일반 지식이다. 금지하는 것은 영업시간·가격·예약 가능 여부·거리 수치·수상 이력 같은 동적 사실의 단정, 확실하지 않은 내용을 이 장소의 사실처럼 쓰는 것, 후기를 지어내는 것이다. 장소에 대해 확실하지 않으면 "이 일대는", "한옥스테이에서는 보통"처럼 지역이나 유형의 맥락으로 구분해 쓰게 했다.

응답 스키마에는 FE가 이미 렌더링하는 `narrative`, `experienceMoments`, `practicalTips`, `nearbySuggestions`를 추가했다. 기존 필드(`tasteTitle`, `vibeTags`, `whyForYou`, `highlight`, `bestFor`, `editorialLead`, `storyParagraphs`)는 그대로 둬서 FE·BE 계약 호환을 유지한다. 서술 필드는 길이와 개수를 자르지 않고 중복만 제거한다. URL·마크업 제거와 승인 placeId·순위 고정은 유지한다.

**IMPLEMENTED — 선택적 리서치(Google Search grounding).** `ONMARU_CURATION_SEARCH_GROUNDING=true`이면 장소별 호출에 `google_search` 도구를 붙여 모델이 그 장소를 직접 조사한다. 응답에는 장소별 `sources`(https 출처 제목·URL, 중복 제거)와 `searchEntryPoint`(Google 검색 추천 HTML)가 붙는다. grounding 호출이 실패하면(모델 미지원, 쿼터 등) 같은 장소를 grounding 없이 다시 생성한다. 기본값은 꺼짐이다. [Grounding 조건](https://aistudio.google.com/docs/terms#grounding-with-google-search)은 grounded 결과를 사용자에게 보여 줄 때 검색 추천(Search Suggestions) 표시와 출처 표시를 요구한다. 따라서 FE가 `searchEntryPoint`와 `sources`를 렌더링하기 전에는 운영에서 켜면 안 된다. 같은 코드베이스의 `screenhanok`이 이미 `google_search`와 구조화 출력을 함께 쓰고 있어 같은 방식을 따랐다.

**IMPLEMENTED — 기타 설정.** `ONMARU_CURATION_TIMEOUT_SECONDS`(기본 20초, 호출 단위)로 시간 예산을 조정한다. Spring 요청 제한 25초, FE 30초 안에 들어가도록 모든 호출을 병렬로 실행한다. 네이버 블로그 결과는 표시 전용 링크로만 유지하고 어떤 프롬프트에도 넣지 않는다.

**IMPLEMENTED — BE `ExplorationCurationController`.** 장소별 서술이 길어지고 grounding 메타데이터가 붙으면 응답이 커진다. 그래서 AI 응답 허용 크기를 256KB에서 1MB로 올렸다. 기존에는 이 제한을 넘으면 큐레이션 전체가 조용히 빈 응답으로 바뀌었다.

**검증.** AI `tests/api/test_curation.py` 6건(절단 없음, 필드 추가, 장소별 호출, grounding 출처 부착·중복/비https 제거, grounding 실패 시 폴백, 부분 실패 격리, URL/마크업 제거)과 전체 스위트 1,493건이 통과했고 ruff·mypy도 통과했다. BE는 `compileJava`와 `*Exploration*` 테스트가 통과했다. **MEASUREMENT REQUIRED** 실제 Gemini 호출의 품질·지연·비용은 로컬에 키가 없어 아직 측정하지 못했다. 16장의 고정 질문 세트로 개정 전후를 비교하고, 장소별 호출 p95와 grounding 사용 시 비용(검색 쿼리 과금)을 확인해야 한다.

**남은 작업.**
1. FE: grounding을 켜기 전에 `sources`와 `searchEntryPoint`를 표시하는 영역을 추가한다(약관 조건). 길어진 `storyParagraphs`를 접기/펼치기로 보여 줄지 정한다.
2. 평가: 동일 run 응답 샘플로 사실성(특히 소규모 한옥스테이의 동명이소 혼동), 동적 사실 누출, 반복을 사람이 점검한다.
3. 비용·지연: 장소 리서치 결과는 사용자와 무관하므로, placeId 단위 리서치 도시에(dossier)를 캐시하거나 사전 생성하는 방안을 다음 단계로 둔다. 질문별 개인화 서술만 요청 시점에 생성하면 grounding을 켜도 지연과 비용을 줄일 수 있다.
4. presentation contract 문서를 실제 응답 스키마(추가 필드 포함)에 맞게 고친다.
