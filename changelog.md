# Changelog

- #225: 공개 관광 텍스트의 영어 현지화 내부 API를 추가했다. 전용 권한·배치/시간 예산·출력 키·숫자·한글 잔류 검증으로 장소 원본을 보존한다.

## 2026-12-03

- #152: pin all five public A2 files and account for 200 user cases / 146 generation-eligible cases through a snapshot-only offline batch command; preserve provenance, deterministic results and explicit failures/missing dependent turns without claiming whole production corpus quality.
- #152: Tier B evidence queries resolve public place IDs through documents.source_id; savepoints isolate caught optional SQL failures so required evidence retrieval can continue in the same snapshot. Real PostgreSQL regressions cover both selectors and failure recovery.

- #152: offline dialog evaluation can assert actual generated place IDs and grounding after execution; incorrect expectations fail without changing retrieval, generation or confirmed conversation state, including the disposable PostgreSQL path.

- #152: nightly preflight removes a prior diagnostic before execution and rejects unexpected exit 0 while preserving command failures; local Bash workflow tests cover these paths without credentials or live APIs.

## 2026-12-01

- #152: opt-in `onmaru-eval dialog`에서 실제 validated 대화 runtime을 실행하고 공개 offline 재생과 격리 DB Python hook 검증 경로를 구분한다. 기존 CLI/gate 기본과 production 배포 경계는 유지한다.

Lightweight human-readable summary of meaningful repository changes. Newest dates go first.

## 2026-11-18

- Added fail-closed Gemini corpus staging, confirmation-gated corpus activation, and a read-only-by-default reviewed-fact loader with transactional apply. Documented staging operations; no staging/production database or feature flag was changed.
- SQL_PLUS_RETRIEVAL now resolves Spring place IDs to exact approved corpus facts when retrieval has no evidence; failed plan reservations release capacity, and malformed lexical UUID values are excluded safely.
- Clarified that AI Engine only binds the opaque Spring query grant to an approved plan; Spring's persisted grant lookup remains the issuance, scope, expiry, and consumption authority.
- Merged AI Engine PR #84 and backend PR #862 to their respective `develop` branches; staging/production data operations remain pending.

## 2026-11-17

- Published the canary role-boundary diagnosis as paired Markdown/standalone HTML with the 2026-10-21 target-pipeline briefing in PR #83; organized AI-RAG docs by topic and repaired local links. Documentation only; no runtime code changed.

## 2026-11-05

- Implemented the W14 privacy-safe progress sink and bounded Spring callback adapter with stable retry ordinals and failure isolation.
- Implemented the W0 private AI↔Spring contract foundation with seven closed DTOs, schemas, canonical plan hashing, authority/revocation validation, and portable accepted/rejected fixtures.

## 2026-11-04

- Added AI-RAG progress event design and W0–W22 implementation graph through PR #27 into `develop`.
- Recorded repository guidance and the active `main`/`develop` branch policy.

## 2026-10-22

- Initialized repository guidance and harness entry files.
- Documented the existing `main` production branch and a staged Git Flow policy.
