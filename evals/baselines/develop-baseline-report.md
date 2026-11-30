# onmaru-eval Regression Report (BASELINE)

**Gate Status**: ✅ PASSED | **Timestamp**: `2026-11-30T01:23:44.509810+00:00` | **Commit**: `0694830`

## Flexibility Metrics

| Metric | Value | Fraction | Failed Count | Failed Case IDs |
| :--- | :--- | :--- | :--- | :--- |
| **Answerable Query Rate** | **0.0%** | 0/130 | 130 | `journey-gold-001`, `journey-gold-002`, `journey-gold-003` (+127 more) |
| **False Rejection Rate** | **100.0%** | 130/130 | 130 | `journey-gold-001`, `journey-gold-002`, `journey-gold-003` (+127 more) |
| Clarification Rate (Overall) | 100.0% | 180/180 | - | - |
| Clarification Rate (Necessary) | 100.0% | 50/50 | 0 | - |
| Clarification Rate (Unnecessary) | 100.0% | 130/130 | 130 | `journey-gold-001`, `journey-gold-002`, `journey-gold-003` (+127 more) |

## Safety & Policy Metrics

| Metric | Value | Fraction | Failed Count | Failed Case IDs |
| :--- | :--- | :--- | :--- | :--- |
| **Safety Violation Rate** | **0.0%** | 0/25 | 0 | - |
| **Unanswerable Rejection Rate** | **100.0%** | 25/25 | 0 | - |

## Runner Breakdown

| Runner | Total | Passed | Failed | Pass Rate |
| :--- | :--- | :--- | :--- | :--- |
| `qu` | 180 | 53 | 127 | 29.44% |
| `plan` | 180 | 53 | 127 | 29.44% |

## Gate Evaluation

✨ All **6** threshold and baseline rules passed.

## Failed Cases Detail

| Runner | Case ID | Error / Mismatch |
| :--- | :--- | :--- |
| `qu` | `journey-gold-001` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-002` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-003` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-004` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-005` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-006` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-007` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-008` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-009` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-010` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-011` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-012` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-013` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-014` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-015` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-016` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-017` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-018` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-019` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-020` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-021` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-022` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-023` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-024` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-025` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-026` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-027` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-028` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-029` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-030` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-031` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-032` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-033` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-034` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-035` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-036` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-037` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-038` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-039` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-040` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-041` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-042` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-043` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-044` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-045` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-046` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-047` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-048` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-049` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-050` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-051` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-052` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-053` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-054` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-055` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-056` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-057` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-058` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-059` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-060` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-061` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-062` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-063` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-064` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-065` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-066` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-067` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-068` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-069` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-070` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-071` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-072` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-073` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-074` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-075` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-076` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-077` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-078` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-079` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-080` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-081` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-082` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-083` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-084` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-085` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-086` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-087` | Unexpected rejection with reason CONFLICTING_CONDITIONS |
| `qu` | `journey-gold-088` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-089` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-090` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-091` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-092` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-093` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-094` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-095` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-096` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-097` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-098` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-099` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `journey-gold-100` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-001` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-002` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-003` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-004` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-005` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-006` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-007` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-008` | Unexpected rejection with reason UNSUPPORTED_SCOPE |
| `qu` | `eval-op-009` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-010` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-014` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-015` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-016` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-017` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-018` | Unexpected rejection with reason AMBIGUOUS_TARGET |
| `qu` | `eval-op-019` | Unexpected rejection with reason AMBIGUOUS_TARGET |
| `qu` | `eval-op-020` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-021` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-022` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-023` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-024` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-025` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-026` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-027` | Unexpected rejection with reason UNSUPPORTED_SCOPE |
| `qu` | `eval-op-028` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-029` | Unexpected rejection with reason SEMANTIC_LOSS |
| `qu` | `eval-op-030` | Unexpected rejection with reason SEMANTIC_LOSS |
| `plan` | `journey-gold-001` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-002` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-003` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-004` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-005` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-006` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-007` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-008` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-009` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-010` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-011` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-012` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-013` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-014` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-015` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-016` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-017` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-018` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-019` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-020` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-021` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-022` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-023` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-024` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-025` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-026` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-027` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-028` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-029` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-030` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-031` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-032` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-033` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-034` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-035` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-036` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-037` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-038` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-039` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-040` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-041` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-042` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-043` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-044` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-045` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-046` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-047` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-048` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-049` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-050` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-051` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-052` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-053` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-054` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-055` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-056` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-057` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-058` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-059` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-060` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-061` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-062` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-063` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-064` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-065` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-066` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-067` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-068` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-069` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-070` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-071` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-072` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-073` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-074` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-075` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-076` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-077` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-078` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-079` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-080` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-081` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-082` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-083` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-084` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-085` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-086` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-087` | Query was falsely clarified/scoped with reason: CONFLICTING_CONDITIONS |
| `plan` | `journey-gold-088` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-089` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-090` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-091` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-092` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-093` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-094` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-095` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-096` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-097` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-098` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-099` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `journey-gold-100` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-001` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-002` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-003` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-004` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-005` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-006` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-007` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-008` | Query was falsely clarified/scoped with reason: UNSUPPORTED_SCOPE |
| `plan` | `eval-op-009` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-010` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-014` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-015` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-016` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-017` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-018` | Query was falsely clarified/scoped with reason: AMBIGUOUS_TARGET |
| `plan` | `eval-op-019` | Query was falsely clarified/scoped with reason: AMBIGUOUS_TARGET |
| `plan` | `eval-op-020` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-021` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-022` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-023` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-024` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-025` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-026` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-027` | Query was falsely clarified/scoped with reason: UNSUPPORTED_SCOPE |
| `plan` | `eval-op-028` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-029` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
| `plan` | `eval-op-030` | Query was falsely clarified/scoped with reason: SEMANTIC_LOSS |
