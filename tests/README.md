# Tests

This project has TWO complementary kinds of tests:

1. **Notebook unit tests** — written as ordinary cells using `fastcore.test`.
   Run via `nbdev-test`. These live alongside the code they exercise.

2. **Acceptance / integration tests** — described in `test_cases.md`.
   Each test case is linked to a requirement (REQ-NNNN) and a notebook cell or
   pytest module that proves it.

`regression.md` tracks bug fixes that must stay fixed; every entry there is a
test that previously failed and must keep passing.

## Files

| File | Purpose |
|------|---------|
| `test_cases.md`     | Acceptance criteria → test mapping |
| `regression.md`     | Bug-fix log with reproduction steps |
| `test_data/`        | Synthetic CSVs / SQL scripts (NEVER production data) |

## Rule

A requirement is not "done" until:

- All acceptance criteria have a passing test.
- The test is referenced in `test_cases.md`.
- `nbdev-test` passes locally and in CI.
