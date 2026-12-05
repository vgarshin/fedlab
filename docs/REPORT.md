# Report analytics

**Report** is the administrator workspace for analysing case submissions and participation in an existing grading run. **Analytics** shows grading statistics. Report reads the run inventory, worksheet and PDFs, and stores its own jobs and report versions. Grading results stay intact.

The in-app **Manual → Report manual** covers the workflow in English and Russian. The Report interface and its Excel and Word exports use Russian.

## Run the whole pipeline

Choose the run, review the ₽1,000 default total budget and select **«Запустить полный цикл»**. The Report worker advances the stages in the background. You can close the tab and reopen Report to see the saved status. The shortcut uses the prepared pilot scope when one exists and otherwise uses the full selected run. It scans eligible presentations, picks recovery candidates automatically, reuses an approved taxonomy or approves a newly validated proposal, and saves the semantic report. The format and example checks remain in place. Use the individual controls below for manual category review or slide selection.

The full cycle accepts ₽1 to ₽1,000. It allows up to one third for recovery, with a ₽100 cap per recovery batch. Category discovery gets up to one third, capped at ₽100. Classification and unmatched-topic analysis share the balance after recovery and category discovery. Candidates that do not fit the recovery allowance are reported as skipped. Each active stage displays progress. If a stage stops, review the error and select **«Продолжить полный цикл»**. A budget stop requires a higher total cap. Completed stages and accepted batches are reused within the job. The five numbered cards show pending, active, finished, and stopped stages. Extraction and classification counts update as work is saved. Extraction keeps each PDF parser isolated, so a failed PDF can be counted separately while the scan continues. Invalid classification or topic batches can be retried in smaller batches, with every call charged to the stage budget.

## Generate a report

1. Open **Report** and select an existing run in **«Проверка»**. For a pilot, enter up to 15 team IDs before preparing the sources. A blank selection includes the full run. The pilot scope applies to the participation totals, table analysis and both downloads. The preparation pins hashes for the Moodle worksheet and source PDFs.
2. Select **«Извлечь таблицы»**. The report worker verifies the source hashes and looks for rows in eligible evaluated PDFs. This step uses deterministic extraction. Unreadable works can count in the participation totals. They contribute no table rows.
3. For an irregular table, use **«Разбор сложных таблиц»**. Select up to 20 slide–table candidates, review their redacted previews, set one budget and confirm the paid Yandex requests. The server checks the total reservation before queueing. The batch panel totals accepted and rejected rows and lets you open the verified values for each candidate. Accepted rows feed the next draft or semantic report. The regular scan has already checked every eligible presentation in the selected cohort, and recovery targets gaps it detected. Resending a saved batch queues unfinished requests without rerunning completed ones. Fedlab checks returned values against the source before they contribute to the report. Each table and slide uses one evidence source, preferring complete cell-derived rows.
4. Select **«Сформировать черновик»** for a quick snapshot based on verified rows and exact aliases for known product types. Use the semantic workflow below for broader analysis.
5. The selected run opens its latest saved report. Use **«Версия отчёта»** to select an earlier version. Download Excel or Word from the selected version. Both files reflect the same saved snapshot. If the selected version was created before the roster or glossary was activated, select a newer version to see the new mappings. The **«Сформировать черновик»** action can verify geography without paid model calls.

## Participation, universities and regions

In **Settings → Participant rosters**, select the run and preview, save and activate its roster using the questionnaire CSV, the championship workbook, or both. The worksheet supplies team membership. The roster supplies university affiliations. With a usable university column, the worksheet can also supply university labels when no roster is attached.

In **Settings → Report settings**, preview the office and university glossary from `data_roo` and `РОО_Город`, review the mappings, and activate a saved version. Geography follows the assigned VTB РОО/БГ office. For example, when both Алтайский государственный университет and Горно-Алтайский государственный университет are assigned to РОО «Барнаульский», both count in **Алтайский край**. Federal districts follow the glossary’s office-region mapping. Missing office mappings remain unmatched. The vertical coverage chart counts linked participants with and without a mapped office region.

Participation counts teams and works from the grading inventory and distinct linked students from the worksheet. The university table counts participants and teams. Region and district tables also show works and represented universities. A team or work can count once in each applicable geography, so sums across geographies can exceed the run total. Each new snapshot records the roster and glossary versions used where available.

## Semantic classification and unmatched topics

Semantic classification lets administrators count comparable ideas across different wording. For example, «деньги возвращаются за покупки» and «начисляется кешбэк по карте» can both count under **«Кешбэк»**. The resulting categories can be compared across banks and within the applicable product, promotion, or age group.

1. In **«Формирование категорий»**, set a ruble cap and run discovery. Yandex proposes categories from up to eight redacted examples per aspect, prioritising recurring wording and coverage across works and checks the sample for gaps. The worker validates the example IDs against the evidence and its aspect. It excludes individual categories with invalid examples or IDs and shows how many were excluded. A malformed reply or a discovery step with no verified categories still stops the job. Review the category names and definitions. Use **«Редактировать категории»** to rename, redefine, add, remove, or merge categories of the same aspect. Save the edits as a new version, then select **«Утвердить категории»**. The version selector lets you return to an earlier proposal or approval for the same scan. Editing makes no model calls. For comparable runs, choose an approved version under **«Утверждённые категории другого запуска»** and click **«Скопировать категории»**. This creates a draft for the current scan. It carries the category names, definitions and provenance. Source-run evidence examples are omitted. Review and approve the copy before classification.
2. In **«Классификация по смыслу»**, set a separate budget and start the job. The worker deduplicates wording by aspect and validates the category assignments in batches. For problems and causes, it can read the product and, for causes, the stated problem from the same row. The additional context helps interpret the target field. The model still needs evidence in that field to assign a category. Each classification record can have multiple approved categories or be marked unmatched. Fedlab computes the rankings and percentages in code.
3. For unmatched row–metric cases with eligible text, the worker can suggest one primary topic and up to two additional topics. For example, a proposal to split a purchase among friends might receive **«Разделение оплаты»**. Open **«Неструктурированные темы»** to see a suggested topic, its quoted text and slide. The worker checks quotations against the source field. Suggested topics are review material and stay outside category rankings and percentages.
4. The panel shows progress and the cost charged or reserved against the cap. A semantic retry reuses completed batches. Increase the budget to resume a job stopped by the cap. Success saves a new report version with the approved taxonomy and the model and prompt versions recorded.

Known names and contact details are redacted before model requests. Records with protected or overlong wording can be left unassessed. The paid taxonomy and semantic stages require a pinned Moodle worksheet. Choose enabled Yandex models under **Models → Analytics**. Edit and publish Russian prompt versions under **Prompts → Analytics**. The default analytics model is DeepSeek V4.1 Flash via Yandex AI Studio. The seeded prompts live in [`prompts/`](../prompts/), and queued jobs pin the configuration they use.

## Read the table rankings

| Table | What it shows |
|---|---|
| 1 · Bank comparison | Product types, problems and causes by bank, including problems observed only at a particular bank in the selected evidence |
| 2 · New VTB products | Product types overall and for the 14–17, 18–22 and 23–25 age bands, plus proposed mechanisms |
| 3 · Promotions | Participation triggers, benefits, channels and goals |

The top-five charts show leading categories. Use **«Показатель»** to open the full ranking for a metric or subgroup. **Доля** is the number of rows carrying a category divided by all rows in the selected group, including unmatched rows. For example, 8 matching rows out of 20 give 40%. Because a row may count under more than one category, the percentages can add up to more than 100%.

Expand **«Проблемы, отмеченные только у одного банка»** for the unranked list and coverage across the five banks. Excel and Word include this list and the full rankings. Exclusivity describes the verified rows in the selected snapshot. Interpret it alongside each bank's row count and unmatched count.

**Несопоставленных** is the number of rows without a category for that particular metric. A row can have a matched product type and an unmatched problem. Missing text, unusable evidence or a gap in the approved taxonomy can leave a row unmatched. Read percentages alongside the denominator and coverage, especially when comparing groups of different sizes or when extraction was partial.

## Review unstructured topics

**«Неструктурированные темы»** starts with the number of represented works out of all works in the report, unique unmatched rows, row–metric cases, and cases with suggested topics. A single row can be unmatched for several metrics. Section and metric counts are deduplicated within each branch. The expandable hierarchy is case table → metric → source row. Open a row to see the suggested themes and cited slide text. The technical row identifier identifies extracted evidence. It is separate from the team ID. Older snapshots that lack row-to-work links show the available coverage instead of assuming every row can be linked.

Developer references are in [API](API.md), [Storage](STORAGE.md), and the [implementation plan](../plans/04-advanced-analytics-report-plan_2026-11-26.md).
