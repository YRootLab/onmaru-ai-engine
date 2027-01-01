# AI 엔진 인계

- 현재 작업 fix/205-maintenance-sweep. [#205](https://github.com/YRootLab/onmaru-ai-engine/issues/205) 조회 응답 제한과 문서 생성 검증. #206 플래너, #208 순서, #194 설명 근거, #210 재시도 검토.
- #112~117 및 #152 실제 평가 관문 점검. 기존 기록은 [이전 인계](docs/session-history/handoff-before-2027-01-01.md) 참조.
- #113, #115, #116, #117 종료. #114는 프론트 #474, #112는 하위 작업과 운영 관찰 대기.
- #205, #206, #208 회귀 통과. #194는 서울 5곳 실제 서술 검토, #210은 운영 비용 및 복구율 비교가 남음.
- #152는 재생 전체 결과 비교를 강화했다. 야간 평가용 GitHub secret, 승인된 전체 데이터와 녹화 실행 경로가 필요하다.
- 오프라인 1,537건 통과, 141건 제외. 별도 PostgreSQL 통합 95건 통과. [정비 보고서](docs/maintenance-report-2027-01-01.md)
- [#194](https://github.com/YRootLab/onmaru-ai-engine/issues/194) 문장부호 차이 중복 수정, #210 복구 측정 후 AI 이미지 AWS 배포.
- [#210](https://github.com/YRootLab/onmaru-ai-engine/issues/210) 설명 지연 계측, #194 근거, [#152](https://github.com/YRootLab/onmaru-ai-engine/issues/152) 야간 인증 및 #112 #114 관측과 포트폴리오 기록.
- #210 첫 장소를 마지막 생성까지 보류하던 문제와 429 즉시 재시도를 수정. #194 주소만 있는 자료의 설명을 간소화. #152 공개 3건으로만 녹화와 재생 검증. 전체 코퍼스·운영 비용 추세는 미검증. [측정 절차](docs/curation-latency.md)
- [#194](https://github.com/YRootLab/onmaru-ai-engine/issues/194) 서술 분량, #210 복구 계측, #152 야간 지표, #114 #112 검증.
- 서울 5곳 실호출에서 4~5개 본문 블록, 6/6회 토큰 확인. 오프라인 1538 통과, 141 제외. 공개 다회 대화 2/2 근거 검증. #114 FE #474 및 #112 주간 관측은 미완료.
