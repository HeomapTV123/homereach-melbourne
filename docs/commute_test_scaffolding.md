# Shared setup for the routing regression tests

The routing test suite repeats process simulation, archive checks and fake
walking-runtime setup across successive experiments. The SonarCloud analysis
on `dd5b936f76e2681231dcd261fe12851e4fd6736b` reported **3.8% duplicated new
code**, above the unchanged 3% limit. Its underlying measures were 1,525
duplicated lines among 39,895 new lines. The four new transfer-candidate
execution modules were absent from the duplicated-file list.

This cleanup moves the repeated test setup into three helpers. It changes
eight existing test modules and removes 276 net lines, including the helpers.
All 77 execution-source fingerprints still match the verified
[Windows transfer checkpoint](commute_transfer_candidates.md#windows-verification).
Historical evidence, routing behavior, fixtures, source pins and production
readiness flags are unchanged. No repeat native Windows run is required.

## What is shared

| Helper | Repeated setup | Checks retained in the scenarios |
|---|---|---|
| `tests/routing_retry_runner_helpers.py` | Source copying, fake worker results, staged evidence, corruption setup, process and CLI checks | Case and retry IDs, original source pins, expected flags and counts, exact altered feeds, failure decisions and summary text |
| `tests/routing_projection_fixture_helpers.py` | Archive and table hashes, declared timetable changes, reproducibility checks | Original and projected clock expectations, service dates, feed identities, complete instance ledgers and independently pinned sidecars |
| `tests/routing_adapter_test_helpers.py` | Native collection stand-ins, street grids and source-backed fake runtime modules | Three-stop and four-stop geometry, cached walking data, mutable objects and adapter-specific instrumentation |

The helpers do not compute expected routing answers from the implementation.
The test scenarios retain their independent expectations and deliberate
corruptions. Shared assertion helpers are registered with pytest's assertion
rewriter so failures still identify the violated check.

## Verification

The affected inventory contains the same **346 test cases** before and after
the change. Test names, function arguments and parameter decorators remain
unchanged. The adapter pair's 33 test-function syntax trees are unchanged.

| Group | Cases before | Cases after |
|---|---:|---:|
| Competing-arrivals runner | 52 | 52 |
| Valid-alternatives runner | 52 | 52 |
| Mixed-feasibility runner | 43 | 43 |
| Query-isolation runner | 36 | 36 |
| Competing-arrivals fixture | 33 | 33 |
| Valid-alternatives fixture | 42 | 42 |
| Interstop-transfer adapter | 46 | 46 |
| Transfer-itinerary adapter | 42 | 42 |
| **Total** | **346** | **346** |

The focused run passed **346 tests in 8.94 seconds**. A separate static and
in-memory review of the runner extraction checked 166 assertion expressions
and their conditional guards, eight original/refactored report and evidence
pairs including object-alias relationships, and all 56 extracted arrival
corruptions including forged sidecar hashes. It found no preservation gaps.

The integrated full suite passed **4,664 tests in 119.47 seconds**, with no
failures or skips. Compilation and dependency consistency checks also pass.
The complete verification record is in the
[checkpoint review](evidence/routing_transfer_candidates_windows_checkpoint_2026-12-17.json).
The isolated environment follows the repository's hashed Linux dependency
lock and offline local-wheel build. An initial setup run omitted installation
of that local wheel, causing one subprocess import failure; installing the
wheel resolved it without a source or test change. That initial failure and
the successful recheck remain explicit in the review record.

## Reliability findings on the baseline

The baseline analysis reported three open reliability issues created on
12 December. Source inspection did not reproduce functional defects behind
these warnings. They required semantic triage separately from duplication;
the completed review is recorded below.

| Sonar issue | Location | Reason to review as a false positive |
|---|---|---|
| `AaJqvxkX4g4v9mwIbuC3` (`python:S4143`) | `scripts/routing_valid_alternatives_oracle.py` | Consecutive assignments update arrays under different dictionary keys, with distinct `original_` and `civil_` prefixes. Neither key overwrites the other. |
| `AaJqbq-hzVP6PkO6Ugk5` (`python:S4143`) | `scripts/routing_competing_arrivals_oracle.py` | The same distinct-prefix assignments update original numeric seconds and civil timestamps independently. |
| `AaJpXIxyFgSv61fTgjb3` (`python:S5796`) | `scripts/routing_query_isolation_oracle.py` | Both `chosen` and `refused` refer to original dictionary objects selected from the same schedules list. Identity intentionally tests whether the passenger retains that specific ride. No dictionary is copied between selection and comparison. |

These three execution modules are part of the frozen source inventories.
Their bytes are retained so the old reports remain bound to the code that
actually produced them. The cleanup does not rewrite historical fingerprints,
add exclusions, change thresholds, suppress rules, or remove behavioral tests.

The baseline's security and maintainability ratings were A, and reviewed
security hotspots were 100%. The baseline reliability rating was C, required
A. A passing pytest run establishes the exercised behavior; it does not by
itself establish a passing SonarCloud gate. The duplication result must be
measured by a new analysis after publication.

## Completed reliability review

On **17 December 2026**, authenticated review resolved all three listed issues
as **false positives**. The issue API confirms `RESOLVED` /
`FALSE-POSITIVE` for each exact key. The reviewed array fields have distinct
keys and storage; the identity comparison retains references to the original
schedule dictionaries. No historical execution source was rewritten.

The [analysis of runtime commit `75e7664a`](https://github.com/HeomapTV123/homereach-melbourne/runs/154461092067)
now passes. Reliability, security and maintainability are A; reviewed security
hotspots are 100%, and the gate API reports 2.5% new duplicated lines against
the unchanged 3% limit. Automatic analysis does not supply measured test
coverage. The [same commit's Actions job](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/50097580424/job/154460243319)
passed all 4,840 tests in 114.07 seconds.

The [Windows final-walk checkpoint review](evidence/routing_transfer_final_walk_windows_checkpoint_2026-12-17.json)
preserves the issue keys, resolutions, update times and quality-gate conditions
for that exact runtime commit. Its 83 execution-source fingerprints match the
accepted Windows and Linux reports. Issue triage changed no source hashes,
quality thresholds, rule exclusions or behavioral tests. The earlier baseline
measurements remain historical observations; subsequent evidence commits are
checked separately after publication.

## Sources for the observed gate

- [Baseline GitHub Actions job: 4,664 tests passed](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/49524848678/job/152473601321)
- [SonarCloud check on the exact baseline commit](https://github.com/HeomapTV123/homereach-melbourne/runs/152474318899)
- [Current PR analysis](https://sonarcloud.io/dashboard?id=HeomapTV123_homereach-melbourne&pullRequest=5)
- [Public quality-gate data](https://sonarcloud.io/api/qualitygates/project_status?projectKey=HeomapTV123_homereach-melbourne&pullRequest=5)

The first two links identify the frozen observations. The current PR and API
links may change when a later analysis or issue review is completed.
