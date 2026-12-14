# Calling the fedlab API from another service

Base address `https://aigrade.tech/api/…` (JSON). The live, always-current reference is the **API** page of the web app (admin only); this file is the short version.

## Keys
* Create a key on the **API** page (admin, browser login). Choose a name, a role and an expiry. The key `fl_…` is shown **once**; only its hash is stored. Revoke it there at any time — it stops working immediately.
* Roles: **viewer** = read-only (runs, works, results, analytics, downloads); **admin** = also upload, start stages, run all, rebuild export, delete runs, settings-free operations. No key can create/revoke keys or use the browser-only admin pages (Prompts, Models, Settings, Users).
* Send the key as `Authorization: Bearer fl_…` or `X-API-Key: fl_…`. When a key is present, cookies are ignored and the browser CSRF header is not needed.
* `GET /api/auth/me` with the key shows who you are acting as (`"auth": "key"`).

## A typical integration
```bash
export FEDLAB_KEY=fl_...   B=https://aigrade.tech/api
curl -H "Authorization: Bearer $FEDLAB_KEY" -H "Content-Type: application/json" -d '{"name":"Autumn lab"}' $B/runs            # -> {"id": 7, ...}
curl -H "Authorization: Bearer $FEDLAB_KEY" -H "Content-Type: application/json" -d '{"name":"lab-autumn-1"}' $B/batches                    # reserve a NEW batch name (409 if it exists); the reply shows the aws commands
curl -H "Authorization: Bearer $FEDLAB_KEY" -d '{"batch":"lab-autumn-1"}' -H "Content-Type: application/json" $B/runs/7/use-incoming   # after `aws s3 cp` to incoming/lab-autumn-1/ (the batch must be valid and unchanged)
curl -H "Authorization: Bearer $FEDLAB_KEY" $B/runs/7                                                                              # wait for "status": "ready"
curl -X POST -H "Authorization: Bearer $FEDLAB_KEY" -H "Content-Type: application/json" -d '{}' $B/runs/7/run-all               # stages 2-4 + export
curl -H "Authorization: Bearer $FEDLAB_KEY" $B/runs/7                                                                              # poll "stages"
curl -H "Authorization: Bearer $FEDLAB_KEY" -o results.zip $B/runs/7/export/zip
curl -X POST -H "Authorization: Bearer $FEDLAB_KEY" -H "Content-Type: application/json" -d '{"confirm":"DELETE"}' $B/runs/7/delete   # later: remove the run (admin only)
```
`GET /runs/{id}/teams` lists the works with their denormalised state; `review_flags` (`s2:HIDDEN_TEXT`, `s2:INJECTION_SUSPECTED`, `s3:MANIPULATION`) are reviewer hints about manipulation attempts and never affect `grade_total`.

## Report analytics

Signed-in browser viewers can use the three snapshot GET endpoints under `/api/reports/snapshots` to read or download aggregate results from completed full-cohort semantic reports. All other Report operations require an administrator browser session. Report POST and PUT operations use the browser CSRF header. The API-key integration described above covers the grading pipeline.

Use `GET /api/reports/snapshots?latest=true` to list the latest completed full-cohort report for each run. Analytics uses this view for both browser roles.

The administrative snapshot response supports `include_row_coverage=true` to add counts of verified rows and works with at least one match, plus the diagnostic counters where available. Viewer responses and both download roles include the aggregate coverage KPIs and rankings. Work coverage is derived from the saved evidence links and omitted if the matched rows cannot all be linked to works. The administrator downloads reproduce the separate diagnostic counters.

For a ranking under `table_metrics`, `denominator` is the count of verified rows in the selected group. Viewer responses supply `unresolved_count`, and administrator responses supply `unresolved_row_ids`. Subtract the unresolved count from the denominator to get the number of unique rows matched on the selected metric. Each `ranking[].count` counts rows in one category, so a row may contribute to several counts. `ranking[].share_pct` is the percentage of all rows in the group. Category labels and definitions come from `taxonomy.categories`. The current Run 12 promotion channels include `channel_bloggers` with the label «Блогеры».

Where saved, `evidence_coverage.tables` contains the work statuses and per-field counts. For a table, `complete + partial` is the number of works with verified rows. The total without verified rows is `works_total - complete - partial`, and its breakdown is `unreadable`, `invalid`, and `missing + not_reviewed`. For an individual field, `rows - missing - protected` is the number of verified rows with available text.

Some rankings provide the optional `unmatched_source` object in both roles. Its integer fields `missing`, `protected`, and `with_text` count only rows without a category for that metric and add up to its unresolved count. The current Run 12 report stores this breakdown under `table_metrics.benchmark.problems`. Consumers should display the breakdown only when it is present.

The download response renders the requested snapshot with the current renderer. The attachment name identifies the snapshot. Download the file again to receive format changes applied to that snapshot.

For a run, `GET/POST /api/reports/runs/{run_id}/pipeline` read or start the server-owned full cycle. `POST /api/reports/runs/{run_id}/pipeline/resume` continues a failed pipeline with the same or increased budget. Supply `cap_rub` explicitly when starting a full cycle, within ₽1 to ₽1,500. The UI defaults to ₽1,000 for a new job. Resume after a budget stop requires an increase and keeps the existing job ID. Status reads report live saved extraction and semantic batch progress. `/api/reports/runs/{run_id}/preparation` and `/table-scan` start or return source preparation and extraction. Use `/recovery-preview` for each candidate and `/recovery-batches` to submit the confirmed hashes and shared cap or read the latest batch. `/recovery-batches/{batch_id}/resume` resends queued items. Use `/taxonomy` for category discovery and review, `/taxonomy/{job_id}/approve` to approve the result, and `/semantic` to start or monitor classification and unmatched-topic detection. `/semantic/{job_id}/retry` resumes eligible unfinished jobs. Semantic start and retry accept a positive cap up to ₽1,500. Manual taxonomy and recovery batch caps remain at ₽100 each. `POST /api/reports/runs/{run_id}/draft` creates the exact-alias draft. Read snapshots at `/api/reports/snapshots/{snapshot_id}` and download from `/api/reports/snapshots/{snapshot_id}/download/{format}`, where the format is `xlsx` or `docx`. See the [Report guide](REPORT.md) for the UI workflow and metric definitions.

## Deleting a run (admin)
`POST /runs/{id}/delete` with `{"confirm": "DELETE"}` (any other/missing word → `400`). It queues a worker job and answers `{"queued": true}` immediately; the run's `status` becomes `deleting` until the job finishes (then the run is gone). The job deletes in four stages — `input/<id>/` and `_work/<id>/` in the data bucket, `<id>/` in the result bucket, then the database rows — and reports `{type: "delete", stage, done, total}` progress on the run's SSE channel, ending with `{status: "done"}` or `{status: "error"}`. Guards: `409` while the run is ingesting or has queued/running items, while it is already `deleting`, and for a `deleting` run on any other write (stage start, run-all, export, upload, config). Failure marks the run `failed` (note: "deletion failed: …"); calling delete again is safe — finished stages list empty and are skipped. The shared answer cache (`_cache/`), the `incoming/` batches and other runs are never touched.

Live progress over SSE: `GET /runs/{id}/events` (browser only; frames are `data: {json}`). The same channel carries ingest progress and run status events.

Errors: `401` bad/expired/revoked key or not signed in, `403` role too low, `404` unknown id, `409` wrong state (e.g. run-all before ingest finished, or deleting a busy run), `402` budget cap reached, `422` invalid input.
