# Legacy gates and stage observations

Issue #118 asks for the rate of rejecting answerable queries. Historically the
implementation also counted expectation failures and execution errors as false
rejections. Those legacy gate definitions remain unchanged for compatibility:

- AQR: passed AND ANSWERED / answerable cases. ANSWERED in qu/plan means the
  stage expectation passed, not that generation produced an answer.
- FRR: FALSE_REJECTION or UNNECESSARY_CLARIFICATION or failed ERROR / answerable
  cases. Failed EXPECTATION_MISMATCH now contributes exactly as failed ERROR did.

No threshold, expected output, corpus or baseline is changed. A new outcome
EXPECTATION_MISMATCH separates completed slot/filter/route comparisons from an
execution exception. `passed` remains false. ERROR is reserved for execution
failure in the qu/plan paths changed here.

`stageObservations` is versioned as `stage-observations.v1`, never read by gates:

| Field | Numerator | Denominator |
| --- | --- | --- |
| explicitRejectionRate | FALSE_REJECTION or UNNECESSARY_CLARIFICATION outcomes | Answerable cases |
| executionErrorRate | ERROR outcomes | All cases in this runner |
| expectationAccuracy | Passed completed normal-path expectation comparisons | Cases marked expectationsChecked |
| searchPlanEntryRate | Non-clarification executable route | Answerable cases with a route observation |
| groundedAnswerRate | grounded=True | Answerable cases with an explicit grounding observation |

Expectation comparisons include slots, filters, operation, route and retrieval
mode; this is not independent per-slot precision. Early rejection branches are
not comparisons. Search-plan entry is not a DB call or actual answer. The CLI
uses its primary runner (plan when selected) for these metrics, not a union of
all runners. Missing stage observations produce null/not measured, never 0% or
100% with an invented denominator. Numerator, measured sample and case IDs are
included. Explicit rejection follows the outcome contract; its interpretation
for other legacy runners that overload FALSE_REJECTION requires separate
runner-specific migration, not a silent change here.

Same A2 corpus on develop 0c23ed8, command:
`uv run onmaru-eval run --suite a2 --output /tmp/a2.json --no-gate`

Legacy before/after: AQR 0/130 and FRR 128/130. New observations: explicit
rejection 21/130; execution errors 0/180; expectation accuracy 0/107;
search-plan entry 109/130; grounded answer not measured. These measurements do
not justify replacing a gate without an explicit future baseline migration.
