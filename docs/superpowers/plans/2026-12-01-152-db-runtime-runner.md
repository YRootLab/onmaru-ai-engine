# #152 격리 DB 검색과 평가 생성 입력 연결

기준은 origin/develop 80eebd4이며 기존 production migration, 공개 `_bundle`,
loopback 임시 container strict 하네스와 E2ERunner/recorder를 재사용한다.
coordinator가 최소 계획과 typed 생성자 버전 주입을 승인했다.

1. E2ERunner 생성자에 immutable `Versions`를 주입하고 planner 이전에 적용한다.
   기본 offline 버전은 유지한다. 실제 승인계획에 전달되는 버전을 회귀 검증한다.
2. 별도 snapshot loader는 DB 연결/DSN/환경 설정을 만들지 않는다. strict 하네스가
   소유한 snapshot에서 승인 버전을 재검사하고 실제 lexical adapter를 실행한다.
   검색 후보와 공개 원문 span 및 검토 fact로만 GenerationInput을 만든다.
3. 기존 strict DB fixture에 원문과 일치하는 공개 합성 reviewed fact를 검증/import한다.
   실제 planner→승인→검색→근거→생성→결과 검증을 전용 고정 cassette로 재생한다.
   정답/점수/승인계획을 fixture로 대입하거나 live provider를 생성하지 않는다.
4. allowlist/제외/철회/버전/근거 변조/무기록/live0 및 기존 offline 회귀를 확인한다.
   full pytest, ruff, mypy와 strict DB를 실행하고 한국어 부분 PR 및 필수 CI를 준비한다.
   coordinator에게 외부 리뷰를 요청하고 merge 전에 결과를 보고한다.

변경 파일은 eval runner와 별도 loader, eval unit/strict DB tests, 전용 cassette,
strict 하네스 문서 및 handoff이다. BE/query policy, 배포와 보호설정은 제외한다.
첫 번째 AC(DB 검색과 실패 CI)를 확장하는 부분 작업이며 dialog/live-nightly/secret
및 develop 전체 corpus AC는 미완료로 둔다. #152는 OPEN을 유지한다.
