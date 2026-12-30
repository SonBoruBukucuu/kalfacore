# Benchmark evidence

Experimental single-machine observations; the numbers below are raw token counters, not subscription allowance, API prices, or a promise of savings. Cached input, uncached input and generated output have different costs and may be weighted differently. Every reported successful comparison used independent checks on both final candidates. Execution of synthetic fixtures did not include the full human review overhead of an unfamiliar production project.

## Representative paired workloads

| Workload | Baseline raw cloud tokens | Hybrid raw cloud tokens | Difference |
|---|---:|---:|---:|
| Compact 36-record extraction | 116,399 | 29,465 | -74.7% |
| Compact 12-module mechanical edit | 45,491 | 29,678 | -34.8% |
| Small checkout, forced interactive MCP | 59,734 | 81,866 | +37.1% |
| Six-module checkout, full DAG manifest | 75,998 | 63,886 | -15.9% |
| Six-module checkout, compact DAG brief | 75,697 | 60,172 | -20.5% |

These are separate runs, not a statistical sample or guaranteed improvement across general tasks. The small checkout loss is important: forwarding routine work through extra cloud turns can cost more than solving it directly. The full-manifest six-module run reduced raw tokens but increased uncached input and output, so its aggregate reduction alone is not a sufficient efficiency signal. A repeat of the three-way benchmark stopped when the MCP operation was denied; no alternative execution or comparison was attempted for that run.

## Latest compact DAG pair (2026-12-29)

Machine: Snapdragon X2 Elite Extreme, 48 GB RAM, Windows ARM64. Local worker: Qwen4-35B-A3B via TriDrake; reasoning effort none. Synthetic interdependent checkout workload, pre-reviewed catalog, equivalent independent evaluator, DAG first.

| Metric | Baseline | Compact DAG |
|---|---:|---:|
| Cached input | 69,795 | 55,145 |
| Uncached input | 5,254 | 4,794 |
| Output | 648 | 233 |
| Raw total | 75,697 | 60,172 |
| Wall time (s) | 29.72 | 34.84 |
| Test methods passed | 39/39 | 39/39 |
| Randomized + boundary cases | 604 | 604 |

Local tasks: 4; input/output 1,658/557; repairs 0. The compact grouping JSON was 94 bytes, expanded manifest 2,341 bytes (representation size, not token usage). Both candidates were independently verified without changing original inputs or tests. The initial failing source in the report is intentionally incomplete; it is not the final baseline-model solution.

Reproduce the fixture locally with `python benchmarks/compact_demo.py --run` or explicitly authorize up to two cloud turns with `python benchmarks/scale_pair.py --run --compact-plan`. Raw logs may contain absolute paths and private model events; do not publish the raw `.localcrew/` directory. Repeat with different order, workload and model/effort pinned before any broader claim. Report failed or denied runs and human verification overhead as well as successes.

## Usage-report utility pilot (2026-12-29)

A new six-module utility computes raw cloud-token comparisons with integer basis points and refuses to classify unverified pairs as lower/higher. It is intended for interpreting the existing benchmark reports, not estimating subscription quota. Initial catalog and tests were written by the parent; the following are two distinct local development runs, not a cloud comparison.

| Run | Result | Local input/output | Time |
|---|---|---:|---:|
| Initial plan | Stopped on downstream dependency-context budget after 16 passing tests | 623 / 397 | 9.08 s |
| Shorter reviewed plan | Last task failed one of ten tests; one allowed repair produced no usable proposal; stopped | 2,565 / 1,406 | 29.52 s |
| Separate manual parent-assisted candidate | Five local modules retained; parent corrected the remaining report assembly; 30/30 test methods (including 300 randomized cases) passed | No further local inference | 0.91 s verification/sample execution only |

The parent-assisted artifact successfully analyzed two existing real paired summary files: the compact run classified all three cloud categories as lower; the full-manifest run classified them as mixed despite lower raw total. The basis-point convention is floor, so the display of individual percentages can differ from conventional rounding. The original project remained untouched. **Neither autonomous local run passed**, and the manual review/edit time and parent token usage were not measured. No savings claim follows from this pilot. All attempts are retained privately; no raw logs or candidates will be automatically applied or published. Follow-up diagnostics distinguish unavailable packages, parsing categories and dependency-context stops; test names now identify the three concrete calculation/wiring requirements without passing raw traceback contents to the local model.

### Requirement-aware repair follow-up

The new reviewed pilot condition allows up to three attempts per task (initial plus two repairs). Old benchmark conditions remain unchanged. All 29 visible test methods in the utility now have explicit reviewer-authored requirement hints, bound to the catalog hash and sent only when their exact test ID fails.

| Run | Outcome | Local input / output | Wall time |
|---|---|---:|---:|
| Initial hint catalog (8 report tests only) | Stopped after repeated invalid-type candidate in a different task, for which no matching hint existed | 1,046 / 441 | 10.58 s |
| Complete hint catalog (29 tests) | All six files, three tasks, 30/30 final test methods including 300 randomized cases; actual compact benchmark summary analyzed correctly | 1,329 / 777 | 13.70 s |
| Controlled seeded repair probe | Deliberately authored bad `basis_change` candidate failed; one actual local repair with matching hint passed 5/5 | 415 / 84 (live repair only) | 3.42 s overall; 2.97 s local call |

The complete-catalog pilot needed zero repairs, so it does not isolate the causal benefit of hints. The separate probe starts from a disclosed handwritten failure and demonstrates one successful live requirement-aware repair; it is not a spontaneous first-draft success or a controlled no-hint comparison. No new cloud benchmark calls or automatic source application occurred. Parent catalog authoring and review overhead have not been measured. This is a successful narrowly scoped experiment, not a general guarantee of repair success.

### Paired usage-report benchmark preflight

Local preflight (same reviewed fixture, known grouping, no cloud calls) passed 30 test methods including 300 randomized cases and correctly analyzed the historical compact pair. Two tasks passed immediately; the third passed after one actual requirement-aware repair. Total local input/output: 2,800/1,333; elapsed 26.81 seconds. Originals remained unchanged. This is a spontaneous repair observation, not a controlled comparison with hints disabled. `report_pair.py --run` is the separate paired cloud/compact experiment; there are no measured results for that pair yet. Each cloud arm receives the same pre-authored fixture catalog, and the baseline produces JSON rather than directly editing files. Human catalog authoring/review and subscription allowance impact are not measured.

The first actual paired attempt stopped in the DAG arm: cloud input 79,592 (73,571 cached), output 306; local input/output 671/446; wall time 31.2 seconds. Task 1 passed 13 tests, task 2 was rejected before execution for generator expressions and disallowed calls. The baseline was never started; no comparison or savings claim. The catalog had not clearly communicated these syntax restrictions to every local task. A fresh, local-only diagnostic on that same split grouping with more explicit requirements passed the first two groups (13 and 8 tests) but stopped when five generated dependencies exceeded the final task's 2,500-character context budget (836/489 local input/output, 10.42 s). Neither rejection was bypassed. The revised paired benchmark requires `direction.py` and `usage_report.py` in their own shared group, with the other four modules grouped by the planner; this is a narrower, changed benchmark condition, not continuation of the failed pair. The same syntax/test and context limits still apply. A new comparison must use matching revised fixture fingerprints.

A fresh local run with the shared report group still stopped at the context gate: the final task and four generated dependencies occupied 2,560 characters, above the 2,500 limit (699/388 local input/output, 9.42 s, first two tasks verified). The next catalog revision shortened redundant prompt prose and requested compact helper bodies; the safety and context limits remain unchanged. No additional cloud call was made.

The shortened-catalog local preflight passed all 30 test methods including 300 randomized cases and the historical sample (2,898/1,295 local input/output; 33.53 s). Two tasks passed first time; the final task passed after one live behavioral repair. The originals were unchanged. All 149 software tests passed, including rejection before execution of an unsafe-syntax fixture candidate and rejection before dispatch of a split-report group. This is one successful local run after two stopped local diagnostics, not a guarantee that every grouping or model response fits.

### Revised paired report result (2026-12-29)

Both arms passed the same 30 test methods including 300 randomized cases, matching actual historical sample outputs and identical fixture/sample fingerprints. Originals and test files remained unchanged. The cloud baseline generated the six-file JSON source artifact; the compact DAG arm generated only the grouping, and the local Qwen4-35B-A3B worker generated the code in four calls across three tasks, including one behavioral repair.

| Metric | Cloud baseline | Compact DAG | Change (DAG vs baseline) |
|---|---:|---:|---:|
| Raw cloud total | 68,153 | 63,674 | -6.6% |
| Cached cloud input | 58,958 | 57,450 | -2.6% |
| Uncached cloud input | 8,223 | 5,965 | -27.5% |
| Cloud output | 972 | 259 | -73.4% |
| End-to-end seconds | 31.95 | 36.59 | +14.5% |

Local input/output: 2,898/1,295. Order: DAG then baseline; cloud model and effort were not explicitly pinned. This is one successful paired observation following the above failed run and changes to the pre-reviewed fixture requirements and grouping constraints. It demonstrates lower observed raw tokens in every reported cloud category on this fixture, not proven subscription-quota savings, measured price, or a general efficiency guarantee. Parent catalog authoring and review costs are not measured. The historical sample analyzed by the candidate reports an earlier experiment; its numbers are not this pair's measured counts.
