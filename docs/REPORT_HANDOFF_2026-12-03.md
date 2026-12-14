# Fedlab Report handoff · 2026-12-03

This handoff records the December 3 implementation and pilot. The December 13 production handover and December 15 revision are in the [Run 12 release record](REPORT_FINALIZATION_2026-12-13.md), along with current downloads and verification.

Start the next session in `/home/vgarshin/yadisk/devopsy/aiedugrading/fedlab`. Read the workspace and Fedlab `AGENTS.md` before making changes. The implementation and validation history is in the [Report plan](../plans/04-advanced-analytics-report-plan_2026-11-26.md). The [operator guide](REPORT.md) and [taxonomy review](REPORT_TAXONOMY_REVIEW_2026-12-03.md) are the quickest references.

## Working state

- **Report** is a browser-session administrator tab at `/reports`. Report and its Excel and Word exports use Russian. **Models**, **Prompts**, and **Settings** use English. **Manual** contains a bilingual [Report section](../web/src/reportManualData.ts). Grading statistics continue to have their own **Analytics** tab.
- The Report worker reads the pinned Moodle worksheet and PDF hashes, scans eligible works, recovers difficult tables with source-checked Yandex outputs, forms and reviews categories, classifies aspect-specific evidence, checks topics against source quotes, and saves an immutable snapshot. The server owns the full-cycle job, continues after browser close, and can resume incomplete work from saved progress.
- Manual controls are still available. **«Разбор сложных таблиц»** can recover batches under a shared limit. **«Формирование категорий»** supports versioned editing, merging, approval, and copying approved definitions from a comparable run. The server uses up to eight discovery examples per aspect, with recurrence and diversity across works. The current model validates each proposed category separately against evidence IDs and aspect.
- Semantic classification can use related fields from the same source row. Problems receive product context. Causes receive the product and stated problem. Mechanisms use product type and uniqueness together. Source text stays intact within the request byte cap. Proposed topics for unmatched rows stay outside the approved rankings.
- **«Неструктурированные темы»** has a KPI summary and an expandable section → metric → row tree. Its counters distinguish unique works and rows from row–metric cases. Each row exposes source information and its technical identifier in the details.
- Participation uses worksheet membership, an activated roster version for university affiliations, and the active glossary for geography. The mandatory rule is **university → VTB РОО/БГ office → office city/region**. For example, both Altai State University and Gorno-Altaisk State University count in Altai Krai when linked to РОО «Барнаульский». Works and teams can appear in more than one geographic breakdown. The local glossary has 87 mapped office entries out of 98. Keep unresolved labels unassigned until verified.
- Database migrations run through `0015_report_pipelines.py`. Local preview is at `http://127.0.0.1:5173/reports`, with the local API at port 8100. Run 9003 is QA. Production run 12 is an archive in local Report and must remain distinct from that QA run.
- The Report worktree contains modified and untracked code, migration, test, prompt, and documentation files. Review `git status --short` before committing. Keep unrelated worktree files and all restricted artifacts out of any commit. This session did not commit, deploy, or start a full-cohort production job.

## Evidence and budget

- Restricted material is under `_reqs/analytics/`. It contains the two participant sources, the original run 12 manifest, labelled samples, snapshots and comparisons. Keep it in approved Fedlab storage. Never read or print secrets. Production input access for the pilot was read-only.
- Original live pilot archive **`6eacd6fb73fbc160f8e7def417ccb6fa`** contains 12 works, 37 worksheet-linked participants, 12 universities, 33 participants mapped to 7 office regions and 5 districts, and 112 verified rows. The live test cost ₽45.91 of a ₽60 cap. Those are pilot figures.
- The 47-category draft **`3eef1ad90e7bc44f5d957f4e2a0b2f4a`** is in `_reqs/analytics/report_run12_taxonomy_curated_2026-12-03.json`. Its 40-category parent is **`c43fb021ae0dd538d33a6a2dadb20987`**. The tested drafts carry the base prompt hash and guarded instructions. The bounded labelled check matched 9/9 targeted examples, 6/6 existing controls, and 7/7 boundary cases. Those tests were selected to check the definitions and do not estimate general accuracy.
- The December 3 pilot used a ₽90 cap. The current production default and maximum are ₽1,000, and the administrator confirms the cap when starting a job. The pipeline limits recovery and formation spending and can carry unused amounts forward. Use the actual ledger and measured coverage for any larger cohort budget.

## Finalization scope

1. Review the completed comparative pilot results below and spot-check the assignments where the drafts disagree. Agree on review and acceptance criteria per metric. Preserve the existing archive and keep unapproved drafts separate.
2. Close the remaining items in the original specification before declaring feature complete. Pay particular attention to reporting per-bank exclusivity with an agreed recurrence rule, category definitions and cited examples, the full rankings and export reconciliation, and any required publication permissions or reviewer evidence access. Some metrics are computed in snapshots and still need a user-facing acceptance check. Keeping the agreed top-five charts is compatible with full rankings.
3. Re-run the local regression suite, frontend build and browser smoke tests at the final revision. The last completed code validation in this session was 144 tests and a successful production-mode frontend build. The live comparisons used the same worker functions in isolated storage. Verify the deployment image and migrations against a staging database and verify worker resume, queue isolation and budget behaviour before rollout.
4. Production deployment and paid full-cohort processing are separate approval decisions. Keep existing grading records, submissions and snapshots intact. Use the verified taxonomy and actual measured cost to propose the full-run scope. Confirm the deployment target and approval before any write to production.

Use `docker compose -f docker-compose.test.yml run --rm test` as the repository test entry point and the commands in [web/README.md](../web/README.md) for the frontend. The local preview build in this session used `npm run build -- --outDir /tmp/fedlab-report-web.0w2tLnSn --emptyOutDir`. The output directory is local and can be recreated.

## Latest pinned comparison

The 40- and 47-category arms both finished on the same verified cohort and identical pins. All 12 PDF hashes and the Moodle worksheet hash match the prior pilot. Shared extraction yielded **112 verified rows from 7 works**, including 73 grid rows and 39 recovered rows. Participation reproduced 37 linked participants, 12 universities, 33 office-region matches, 7 regions and 5 districts.

| Metric | Unmatched with 40 categories | Unmatched with 47 categories |
|---|---:|---:|
| Classification records out of 265 | 163 | 144 |
| Row–metric cases | 173 | 153 |
| Bank comparison problems out of 71 | 48 | 43 |
| Bank comparison causes out of 71 | 59 | 52 |
| New product mechanisms out of 21 | 12 | 12 |

The run cost an estimated **₽76.5113 out of ₽90**, including ₽9.6972 shared recovery, ₽33.6785 for the parent and ₽33.1356 for the curated arm. The parent arm paused near the end of unmatched-topic checks and resumed from its exact checkpoint under the original combined cap. Both arms produced validated snapshots and Excel and Word exports.

The 47-category arm made 20 assignments to new categories. A literal review of those assignments found **10 supported, 8 unsupported and 2 ambiguous**. Six of eight spending-reward cause assignments lacked an explicit comparison with saving. Both automatic-saving assignments lacked evidence of automatic saving towards a goal. Two minimum-spend or balance assignments implied a threshold without specifying one. Keep the 47-category version in draft until these cases are resolved. Preserve the supported product, trigger and benefit additions for the next revision.

Restricted outputs in `_reqs/analytics/`:

- `report_run12_curated_pilot_prior_2026-12-03.{json,xlsx,docx}` · 40-category snapshot `11573afa05201fb413fbbd9163493859`
- `report_run12_curated_pilot_curated_2026-12-03.{json,xlsx,docx}` · 47-category snapshot `2288c351acb9032e5e5e078dca9db809`
- `report_run12_curated_pilot_comparison_2026-12-03.json` · shared scope, spend and the 20-assignment review

## Follow-up validation

A 46-category draft was saved as `_reqs/analytics/report_run12_taxonomy_curated_revision_2026-12-03.json`. Its source-review criteria are in the [taxonomy review](REPORT_TAXONOMY_REVIEW_2026-12-03.md). The targeted paid classifier replay passed 22/22 saved validation cases and corrected 7/10 disputed assignments for an estimated ₽4.1495. One unsupported spending-linked cause and both ambiguous thresholds remained. The browser, Excel and Word now show observed single-bank problems and coverage for the five banks. Word includes the full rankings. The recurrence rule for ranking exclusive categories remains a stakeholder decision.

The 144-test regression suite and frontend production build passed. A headless browser smoke test loaded the archived Run 12 through mocked API responses. Excel and Word rankings and the five-bank tables reconciled for both pinned snapshots. An isolated PostgreSQL 16 instance applied the upgrade from 0005 to 0015. These checks used local images and did not exercise a deployed staging stack.

A second 46-category revision cleared both threshold cases and retained one unsupported cause assignment. The conservative 45-category candidate `4e07f95bf86b2952fbc0c98b2043e809` defers that cause category. Its focused check preserved both cause controls and left the six unsupported causes and one previously supported cause unmatched. Cumulative replay spend was ₽8.4322 of ₽12.

## Local staging deployment check · 2026-12-04

Built the API/worker and Nginx release images and ran them on an internal Docker network with isolated PostgreSQL 16, Redis 7, and local object storage. The initial API startup exposed unreadable prompt files in the release image. The Dockerfile now sets prompt ownership to the runtime user.

The rebuilt stack applied migration 0015. The smoke check served Report through Nginx over TLS, verified administrator session access, loaded an archived snapshot into the isolated database, and downloaded readable Excel and Word files. A queued job stayed off the grading queue and ran when the Report worker restarted. A synthetic budget stop rejected resume at the same cap and kept the pipeline ID after a permitted increase. No real provider requests were sent from staging.

The independent holdout passed 10 of 12 checks from five previously unused works. A revised 45-category draft clarified the threshold definition and passed all 12 on replay, after adjudicating one initial label. Holdout and replay together cost ₽3.0859 of ₽8. See the [taxonomy review](REPORT_TAXONOMY_REVIEW_2026-12-03.md) for the distinction between the two results.

The remaining release decisions are taxonomy approval, the exclusivity recurrence rule, reviewer evidence access, partial publication, and separate production deployment and cohort processing approval.

## Production release · 2026-12-04

Deployed the administrator Report feature to `fedlab-01` at `aigrade.tech/reports`. The release backed up PostgreSQL and retained the previous application images before switching over. Production reached migration 0015. The pre- and post-release counts match at eight grading runs and 381 teams. The Report worker health check, public frontend bundle, API health endpoint, anonymous Report API rejection, and the default Report model and prompt registry were verified. The frontend package audit flagged existing React Router advisories. This release made no dependency upgrade.

The release shipped the Report application. The local candidate taxonomy and pilot artifacts remain in restricted storage. A paid production run, approval of the taxonomy, and stakeholder publication remain pending.

## Suggested prompt for the next session

> Refactor the Fedlab UI and menu. Start with the UI and menu refactor handoff below and read the workspace and Fedlab `AGENTS.md`. Preserve the validated Report workflow and its administrator access. Use the accepted Run 12 snapshot as the read-only reference.

## Full Run 12 report

Production saved snapshot `fbcab82040baf25e84bf74be3aa5484a` after completing 6,491 planned
model classifications and 4,027 topic cases. Recorded spend was ₽899.3019 of ₽920.
Table extraction succeeded for 271 of 272 eligible works. The report used 2,820 verified rows
from 201 works. Recovery skipped 897 candidates. The participation source covered 278 works,
870 linked participants, 99 universities, 35 office regions, and eight federal districts.
Of the linked participants, 794 mapped to an office region.

The saved snapshot hash was verified, and its Excel and Word exports agreed on 112 ranking
rows. The Excel geography totals matched the snapshot. The report is available to administrators
under Run 12 in the Report version selector. Stakeholder publication remains a separate decision.

## UI and menu refactor handoff

The Report workflow is deployed on `fedlab-01`. The user accepted the full Run 12 report.
Start the next session in `fedlab/` and read `AGENTS.md`, the [operator guide](REPORT.md),
and this section before changing navigation. Use snapshot `fbcab82040baf25e84bf74be3aa5484a`
as the production acceptance baseline. The six-team versions and the partial full-cohort
review draft remain available for testing version switching.

| Area | Entry point and behavior |
|---|---|
| Menu | `web/src/components/Layout.tsx` lists the top navigation. `web/src/App.tsx` owns the routes and administrator guards. Runs, Analytics, Playground, and Manual are available to both roles. Report, Prompts, Models, Integrations, Settings, Users, and API are administrator-only. |
| Report | `web/src/pages/ReportPage.tsx` owns run and version selection, the five-stage full-cycle card, individual controls, the category editor, participation, rankings, and export links. `web/src/reportSnapshot.ts` parses the immutable snapshot. The run-scoped controls share one keyed fragment. |
| Settings and Manual | `ReportRosters.tsx` attaches a roster to a run. `ReportSettings.tsx` manages the shared office glossary. Settings, Models, and Prompts are in English. Report is in Russian. `reportManualData.ts` owns the bilingual instructions linked from Report. |
| Backend | `api/routes/reports.py` owns the administrator endpoints and reads live scan and semantic checkpoints for the progress card. `worker/report_pipeline.py` advances the pipeline. `worker/reports.py` consumes the dedicated `fedlab:report` queue. `core/report/` handles source verification, recovery, classification, topics, aggregation, and exports. |

The full-cycle UI defaults to ₽1,000 for a new job. Existing running and failed jobs keep
their saved caps. The API requires an explicit cap when starting a job and accepts up to
₽1,000. Individual recovery batches and taxonomy runs are capped at ₽100. Resume reuses
the same job and validated checkpoints. The production Run 12 cap was ₽920 and its
recorded cost was ₽899.3019. Report uses its own metering. Shared grading response caching
was deferred at the user's request.

For the refactor, verify administrator and viewer navigation, direct links and browser
back behavior, repeated run switches, snapshot version switches, live stage and budget
states, both downloads, and the link to the Report manual. Desktop layout uses inline
labels and controls, compact buttons, numbered stages, and a two-column category editor.
Narrow screens wrap controls and move the category definition below the other fields.
Use mocks or local QA run 9003 for job-start tests. Existing production reports can verify
read-only navigation and downloads.

Scope left for later decisions includes stakeholder publication, reviewer evidence access,
and a recurrence rule for ranking single-bank categories. The Report currently lists
observed single-bank categories without ranking them. The 45-category candidate remains
a restricted draft. The accepted full Run 12 report used its own automatically discovered
taxonomy. React Router advisories recorded during release remain open.

The feature and documentation changes remain in the Fedlab worktree. Review `git status --short` before grouping them into a commit. Keep restricted analytics files and unrelated work out of that commit.
