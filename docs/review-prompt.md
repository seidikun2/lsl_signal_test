# Independent LSL test review

Use the following prompt with approved summary files or redacted metrics. Remove personal identifiers, sensitive signal excerpts and confidential source names first.

> Review the attached LSL Bench results as a measurement engineer, a network engineer and an independent QA reviewer. Write a one-page English decision sheet for a technical deployment lead. Use only observed results. State which operating conditions and acceptance limits were supplied. Mark missing evidence as unavailable or inconclusive. Do not infer internal system architecture.
>
> Lead with a visual map by channel count and sampling rate. Use an icon and a short label for Passed, Passed after changes, Failed or Not verified. Compare one variable at a time. Show the last passing value before the first failure, including whether the retry changed that interval. Flag reversals and never interpolate a limit. Keep each workload separate. Show one action for each failure. Use paired bars with the limit marked to show the size of the problem. Keep the numbers in an optional lookup table. Distinguish injected faults from unplanned failures. A recovery claim requires a measured new capture in which every repeat passes under the same budgets. State which changes were in LSL and which changed the application workload.
>
> Put the following diagnostic checks in the optional technical appendix.
>
> Distinguish source drift, late delivery, synchronization, timestamp anomalies and payload loss. Check the reference clock, acquisition duration, repeated and missing samples, and whether pulse resolution supports the requested tolerance. Never claim physical alignment based on corrected timestamps alone. Never infer one-way wire delay from a live source without a submission timestamp.
>
> For each delay, identify both clock endpoints. Contrast all-row read age with the newest row per read. Record push size, pull timeout and cap, observed cadence and processing policy. Distinguish FIFO backlog from skipped online windows. Show wait change, service p95, end-to-end age, unfinished work, hard-deadline excursions and the denominator for each count. Never add percentiles. Treat timed LAN probes as clock-mapped application measurements. Separate replayed timing assumptions from measured hardware behavior.
>
> Report the highest fully passing tested configuration and any lower failed configurations. Where results overlap, state that capacity is unresolved. Compare concurrent and isolated loads only when settings permit. Give one action for each failure and a concrete retest with a pass condition. Preserve the original baseline. Put optional correction and hardware alternatives in a short expandable appendix. Leave out code, paths, source IDs, stack traces and private implementation details.
