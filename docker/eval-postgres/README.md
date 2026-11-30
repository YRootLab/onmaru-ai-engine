# production schema를 재사용하는 격리 평가 DB

저장소 루트에서 `bash scripts/test/eval-postgres.sh`를 실행합니다. 외부 DSN이나
운영 DB 설정을 읽지 않고 새 컨테이너와 loopback 임시 포트를 만들며 종료 시 해당
컨테이너/볼륨만 삭제합니다. 기존 production 서비스나 볼륨은 사용하지 않습니다.

이미지는 공식 ParadeDB `0.27.0-pg17`의 multi-platform digest를 고정합니다.
실제 초기화 시 PostgreSQL17, pg_search0.27.0, vector0.8.6을 검사합니다.
확장 의존성은 [공식 release](https://github.com/paradedb/paradedb/releases/tag/v0.27.0)와
실제 고정 이미지에서 확인했습니다. production migration `migrations/ai/001`부터
`005`까지 원본 파일을 복사해 순서대로 실행하며 별도 DDL 분기를 두지 않습니다.
기존 PG16 독자 documents/reviewed_facts seed는 제거했습니다.

새 DB는 schema만 준비하며 활성 corpus를 임의로 만들지 않습니다. 통합 검증의
고정 공개 합성 문서/청크/384차원 단위 벡터 bundle은 기존 `_bundle()` 레시피로
생성하고 실제 `PostgresCorpusStore.stage → activate → snapshot`을 거칩니다.
문서 기준시각·UUID·revision·content hash·벡터는 고정되어 있으며 벡터는 검색 모델
품질의 증거가 아닙니다. 실제 repository의 BM25 SQL/pgvector 경로를 실행하고
예상 점수를 결과에 대입하지 않습니다. 생성 입력/runner 연결은 다음 독립 범위입니다.

각 테스트는 격리 DB의 ai schema만 새로 만듭니다. migration이 생성한 현재 DB
트랜잭션 시각의 heartbeat로 시작하며, 이후 오래된 seed를 자동 갱신하거나 미래로
조작하는 로직은 없습니다. stale 검증은 고정된 과거시각을 넣어 반드시 실패시킵니다.
철회 테스트의 heartbeat는 명시적 RevocationLedger 이벤트와 함께 기록합니다.

검증 범위는 공개 상태 CHECK, 활성 revision, 요청의 corpus/config/dictionary/
revocation 버전, allowlist/excluded, 장소/출처 철회, stale heartbeat, sequence 불일치,
BM25 index 누락 및 실제 lexical/dense/hybrid SQL입니다. production 저장소는 PUBLIC
이외 문서를 허용하지 않으므로 비공개 문서가 snapshot에 들어가는 것부터 거부합니다.

필수 CI의 verify job에 동일 스크립트를 추가했습니다. image/migration preflight는
확장 부재·버전 불일치를 실패시키고 strict 검색 fixture도 skip하지 않습니다.
로컬 warm-cache build/초기화/19개 DB 테스트는 수 초이며, CI cold image pull/build
비용은 별도 추가됩니다. DB memory limit은 1GiB, 준비 대기는 최대30초입니다.
기존 verify timeout20분은 유지합니다. 운영 활성화/성능/전체 corpus 평가의 증거가
아니며 #152 dialog·생성 runner/DB 연결·실제 야간 LLM 녹화는 미완료입니다.
