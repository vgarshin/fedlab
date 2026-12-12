# Run 12 report finalization

The final report was saved on December 13 at 00:09 Moscow time. Analytics opens snapshot `6b821360a5c82109c7ae5f10e425b7b8` for Run 12. The December 12 snapshot `2074be17039dc2541e6d393b667bbdb3` is retained in storage. [Open the current coverage KPIs](https://aigrade.tech/analytics?run=12#report-coverage)

## Scope and reconciliation

| Source table | Previous rows | Excluded rows | Restored rows | Final rows | Works with verified rows |
|---|---:|---:|---:|---:|---:|
| 1 · Bank comparison | 2,030 | 74 | 0 | 1,956 | 183 |
| 2 · New products | 531 | 8 | 8 | 531 | 151 |
| 3 · Promotions | 676 | 0 | 8 | 684 | 188 |

All tables reconcile to the 278-work grading cohort. Each coverage summary identifies works with evidence, works without verified rows, five unreadable works and one failed scan. The saved source inventory includes a further disqualified work among the works without verified rows. The 597 deferred candidates refer to work, slide and table combinations. They do not measure the number of missing rows. Blank and protected fields are counted separately within the included evidence.

The evidence review excluded 50 Table 2 rows misread as bank comparison, 21 rows taken from cross-references or conclusions, seven combined comparison entries without separate product and cause fields, and four campaign rows misread as new products. Each exclusion retains its team, slide, row ID and reason. The check retained 23 positive controls. In particular, team 727 slide 6 contains both a bank comparison and a new product. Team 739 slide 5 is a summary. Both card controls remain in the debit ranking.

The audit restored eight proposed products and eight promotions from teams 668, 727 and 764. For these cells the replay verifies the pinned PDF hashes and reads from reviewed column bounds. Every previous Table 3 classification still contributes to its original category. A restored record can abstain when the existing definitions do not cover the source. Table 2 uses the approved task-based taxonomy with one primary mechanism per product and distinct counts for products and works.

## Classification review

| Metric | Previously unmatched | Finally unmatched |
|---|---:|---:|
| Table 1 · Product types | 780 / 2,030 | 480 / 1,956 |
| Table 1 · Problems | 1,598 / 2,030 | 1,479 / 1,956 |
| Table 1 · Causes | 1,241 / 2,030 | 1,149 / 1,956 |
| Table 2 · Mechanisms | 63 / 531 | 59 / 531 |

The targeted review covered 102 Table 1 row–metric pairs and added 16 categories. The checks include explicit financial thresholds, cashback category changes, funding limits, missing student benefits, and cases where the available field describes a feature, an effect or a desired result. These controls check category boundaries. They do not estimate cohort-wide accuracy.

The final snapshot reconciles 9,666 primary row–metric pairs, of which 4,172 are unmatched. It reuses 3,902 suggestions with matching source fields and slides. Suggestions are presented separately from official rankings. Ranked categories include definitions and counts of examples available in the evidence. The administrator version includes up to ten distinct examples with a row identifier and slide. The viewer version includes the aggregate coverage, definitions, rankings and example counts.

## Release and verification

The deployment rebuilt API, Report worker and Nginx from the reviewed file list. PostgreSQL was backed up and the previous images were retained. The first restart exposed restrictive file permissions in the release archive. The deployment corrected the permissions and rebuilt the affected images before publishing. The API and Report worker health checks passed.

The TypeScript production build and 151 automated tests passed. The release used saved classifications, targeted review and deterministic PDF extraction. Added provider spend was ₽0.

The authenticated browser check verified the current and archived versions and opened the Excel and Word downloads under both administrator and viewer roles. The administrator check confirmed that the recovery cases and category list start collapsed with their counts visible.

The replay and its review manifest are stored under the restricted project requirements directory. The manifest contains the reviewed record decisions and source-cell coordinates. The production verification record contains the snapshot identifier, timestamp, coverage and comparison counts.

## Minimum row coverage

The current report counts each verified row once when at least one primary metric is matched. Run 12 has 2,849 matches across 3,171 rows (89.85%). The three table totals are 1,663 of 1,956, 505 of 531 and 681 of 684. VTB has 355 of 424 matched rows (83.73%). These aggregates are calculated directly from the saved rankings.

In the original classification checkpoint, the model abstained on all 342 usable problem fields among the 351 currently unmatched VTB problem rows. The other nine comprise four blank fields and five with protected text. This count relates to the problem metric. The row coverage includes matches on product type and cause.

## Customer handover

The dashboard opens this snapshot automatically. Fresh authenticated downloads are generated from the same snapshot with the current format. Use the **«КПЭ охвата»** sheet in Excel or the heading with the same name near the start of Word to identify the current version. [Dashboard](https://aigrade.tech/analytics?run=12#report-coverage) · [Excel](https://aigrade.tech/api/reports/snapshots/6b821360a5c82109c7ae5f10e425b7b8/download/xlsx) · [Word](https://aigrade.tech/api/reports/snapshots/6b821360a5c82109c7ae5f10e425b7b8/download/docx)

The release recalculated all rankings and mechanism decisions from 7,521 saved classification records. It reconciled all 4,172 unmatched row–metric cases with the stored fields and verified the slides and quotations for the 3,902 cases with suggested topics. The browser check compared all nine charts with the saved metrics under both roles. Each of the four role and format combinations contained the same 249 ranking rows and matching coverage values.

| Administrator diagnostic counter | Count | Denominator | Share |
|---|---:|---:|---:|
| Works with at least one unmatched metric | 215 | 278 | 77.34% |
| Rows with at least one unmatched metric | 2,428 | 3,171 | 76.57% |
| Unmatched row–metric pairs | 4,172 | 9,666 | 43.16% |
| Unmatched pairs with a suggested topic | 3,902 | 9,666 | 40.37% |
| Rows with a suggested topic | 2,339 | 3,171 | 73.76% |

The five labels and their framed values align within each responsive row. Layout checks covered widths of 1,440, 900 and 390 pixels. The administrator's Excel and Word files include the same five counters. The deployed application source matches commit `d482ada`. The TypeScript production build, 153 automated tests and production health checks passed. The handover uses the saved snapshot and incurred no provider charges.

## Coverage KPIs in the report

The main report opens with four coverage KPIs. It uses the same saved snapshot and the same at-least-one rule in Analytics, Excel and Word. The administrator's individual-metric diagnostics are collapsed below the rankings.

| Primary KPI | Count | Denominator | Share |
|---|---:|---:|---:|
| Works with at least one match | 216 | 278 | 77.70% |
| Works with no match | 62 | 278 | 22.30% |
| Verified rows with at least one match | 2,849 | 3,171 | 89.85% |
| Verified rows with no match | 322 | 3,171 | 10.15% |

Of the 62 works with no match, 61 have no verified rows and one has verified rows with no match. The cohort has 217 works with verified evidence and 216 with at least one match.

Fresh production Excel and Word downloads were checked under both roles after the direct KPI link was released. Each file contains the four coverage KPIs above and the same 249 ranking rows as the current dashboard.
