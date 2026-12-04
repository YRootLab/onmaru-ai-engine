# #152 dense/hybrid와 평가 생성 연결

기준 develop7a79604, feature/152-dense-hybrid-generation. Coordinator가 아래 최소
범위를 승인했다. #152 OPEN이며 열린 외부 PR/담당 없음부터 확인했다.

1. lexical loader의 route 제한을 유지하고 공개 근거/검토 fact 조립만 내부 함수로 추출.
2. 별도 routed loader는 trusted 격리 snapshot과 실제 HybridRetrievalCoordinator를
   주입받는다. production 전체 factory는 model/secret/live 의존성 때문에 호출하지 않는다.
   실제 VectorSearcher/EmbeddingService와 BM25/RRF를 사용하며 승인계획/버전/route,
   결과 stage/run/plan/versions 및 권한을 재검증한다. relaxation=False, COMPLETE만 생성.
3. strict 하네스의 기존 고정 공개 384차원 backend/bundle로 실제 pgvector SQL을
   실행한다. profile/차원/정규화 검사를 생략하지 않는다. 고정 벡터는 실제 E5 모델
   품질이나 production 전체 factory 검증의 증거가 아니다. 검색 점수/기대답 치환 금지.
4. 실제 planner의 dense/hybrid 승인→검색→근거→GenerationInput→실제 Generator
   PLAYBACK_ONLY를 공개 전용 cassette로 실행한다. 정상/DEGRADED/FAILED/NO_EVIDENCE,
   버전/필터/철회/source/span/실패/live0와 기존 lexical/CLI 회귀를 검증한다.
5. full pytest, CI범위 ruff/mypy, strict DB 및 필수 CI, 한국어 부분 PR을 준비하고
   coordinator 외부리뷰를 요청한다. 외부리뷰 전 merge 금지, 운영배포 금지.

변경은 eval database.py 공통조립, 새 routed_database.py, unit/strict tests,
전용 고정 cassette, strict README/계획/handoff에 한정한다. Router/vector/BE/query
정책을 수정하지 않는다. DB설정/외부 DSN/model/secret/live fallback을 추가하지 않는다.
AC는 두 검색 route의 고정 공개 DB→생성 연결/실패 CI만 부분 확장한다.
dialog/live-nightly/전체 corpus/secret은 미완료로 명시하고 #152를 닫지 않는다.
