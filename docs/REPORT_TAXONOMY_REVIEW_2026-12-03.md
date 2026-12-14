# Run 12 taxonomy review

Review of the saved 12-work pilot, snapshot `6eacd6fb73fbc160f8e7def417ccb6fa`. The report analysed 112 verified source rows and used 24 categories proposed from a small sample. It recorded 175 unmatched classification records out of 265 (66.0%). The breakdown below counts unmatched source row–metric pairs. Multiple metrics can refer to the same row.

The December 15 full-cohort revision added the «Блогеры» promotion channel from a review of the saved Table 3 evidence. Its definitions, counts and downloads appear in the release record. [Run 12 releases](REPORT_FINALIZATION_2026-12-13.md#december-15-revision)

## Coverage by metric

| Report section and metric | Rows | Unmatched | Share |
|---|---:|---:|---:|
| Сравнение банков · Типы продуктов | 71 | 20 | 28.2% |
| Сравнение банков · Проблемы | 71 | 51 | 71.8% |
| Сравнение банков · Причины | 71 | 53 | 74.6% |
| Новые продукты · Типы продуктов | 21 | 7 | 33.3% |
| Новые продукты · Механики | 21 | 16 | 76.2% |
| Акции · Условия участия | 20 | 14 | 70.0% |
| Акции · Выгоды | 20 | 15 | 75.0% |
| Акции · Каналы продвижения | 20 | 7 | 35.0% |
| Акции · Цели акций | 20 | 6 | 30.0% |

Benchmark problems and causes account for **104 of 189 unmatched row–metric pairs (55.0%)**. Promotions have high unmatched shares for both triggers and benefits. Six promotion pairs have no reviewed suggested topic. Metrics use different classification rules, so the 189 row–metric pairs and 175 unmatched classification records have different denominators.

## Proposed changes for the next taxonomy draft

These are review candidates. The quotations establish representative source support. They do not measure category coverage or accuracy.

| Aspect | Proposed category | Include when the row says | Source example |
|---|---|---|---|
| Тип продукта | Подписка | A subscription is the product being compared | «Подписка» |
| Тип продукта | Брокерский счёт | An account for investing through a broker is named | «Брокерский счет» |
| Тип продукта | Кредитная карта | The product is explicitly a credit card | «Кредитная карта» |
| Тип продукта | Вклад | The source describes a bank deposit | «Вклад» |
| Проблема | Сложный старт для новичков | A product or service has a high barrier to initial use | «Сложный порог входа для новичков» |
| Проблема | Списания по подпискам трудно планировать | The user cannot predict subscription charges or their timing | «списание не запланировать» |
| Условие участия | Приглашение друга | Referral or sharing an invitation is the required action | «клиент отправляет другу ссылку из приложения» |
| Выгода | Повышенный кешбэк | The customer receives an increased cashback rate or amount | «получает повышенный кешбэк рублями» |
| Выгода | Бесплатный доступ к подписке | The promotion gives free access to a subscription | «доступ к подписке» with the preceding «бесплатный» in the same source quotation |
| Канал | Социальные сети | The promotion is advertised through social platforms | «Социальные сети (TikTok, VK Клипы)» |

## Corrections to test before approval

- **Separate the customer's action from the reward.** One «Выгоды» diagnostic suggested «Приглашение друга» and cited only sending a link. That phrase supports a trigger. The benefit needs explicit evidence of what the participant receives.
- **Check existing categories before adding synonyms.** «Дебетовая карта» was suggested for a comparison row even though the catalogue already contained that category. Compare the underlying source field and the classifier's decision before adding another label.
- **Keep mechanisms tied to what makes the idea distinct.** Several unmatched mechanism rows received a debit-card topic. Review the uniqueness field for a specific feature before turning these into mechanism categories.
- **Review causes against the stated problem.** A verified quote can describe a consequence or repeat the product feature. For example, «неожиданное списание сокращает бюджет» describes an impact on the user. Confirm that a cause explains what produced the problem before adding it.
- **Keep fixed goals separate from the taxonomy revision.** «Цели акций» uses a separate mapping. The exact alias «Повышение частоты использования» is now recognised when generating a new snapshot. Test broader phrasings separately.

## Pilot acceptance check

On the same pinned sample, compare current and revised results by metric. Manually label examples from both matched and unmatched rows, with separate checks for exact matches, extra labels, missed labels, and valid abstentions. Include negative examples such as a referral action in a benefit field and a debit-card label in a mechanism field. Check the percentage calculations and coverage before revisiting the full-cohort estimate.

The pilot archive is read-only. This review leaves its approved taxonomy and saved snapshots intact. Applying the candidate changes and rerunning classification requires a runnable copy of the pilot scope or a staging run. Production approval remains separate.

## Targeted A/B comparison

The candidate draft retains all 24 approved categories and adds the 10 proposals above. It was compared with the current taxonomy on the same 17 manually labelled, redacted excerpts across seven aspects. Both arms used DeepSeek V4.1 Flash via Yandex AI Studio and the pilot's exact classification prompt, version 2. Each arm returned valid responses for all 17 excerpts. The comparison used 14 calls and cost an estimated ₽2.598.

| Check | Current taxonomy | Candidate taxonomy |
|---|---:|---:|
| Exact agreement with reference labels | 7 of 17 | 17 of 17 |
| Cases targeting the new categories | 0 of 10 | 10 of 10 |
| Cases with existing categories | 4 of 4 | 4 of 4 |
| Cases expected to remain unmatched | 3 of 3 | 3 of 3 |

On the current taxonomy, nine gap cases were left unmatched. The tenth, increased cashback, was assigned to «Бонус к ставке или сумме накоплений». The candidate correctly classified all ten targeted cases and preserved the four existing assignments and three expected abstentions. The test deliberately includes examples that motivated the new categories. Its result checks those changes and provides no independent evidence of generalisation across unseen works. Causes and product mechanisms still need broader coverage review.

The candidate draft and the comparison records are saved alongside the restricted pilot artifacts. The next acceptance test should use a wider, independently labelled sample, particularly causes and mechanisms, before approval.

## Follow-up check on causes and mechanisms

The reference labels were written before inference for 12 additional excerpts from five run 12 works. None of the excerpts repeated the targeted A/B inputs. They still come from the same pilot and can overlap with the original taxonomy's source corpus. The 24- and 34-category versions have identical cause and mechanism categories, so each aspect was sent once using the pinned model and prompt. The two calls returned valid decisions for all 12 excerpts and cost an estimated ₽0.6553.

| Aspect | Exact reference agreement | Correct existing labels | Correct abstentions | Incorrect labels on gaps |
|---|---:|---:|---:|---:|
| Причины | 6 of 8 | 1 | 5 | 2 |
| Механики | 4 of 4 | 1 | 3 | 0 |
| Total | 10 of 12 | 2 | 8 | 2 |

Ten excerpts describe concepts outside the shared taxonomy. Eight were correctly left unmatched. On the other two, the classifier assigned «Отсутствие устойчивого дохода» from a mention of irregular income. The excerpts describe planning contributions and matching payment schedules to incoming funds. The existing definition specifically describes the inability to set aside large amounts without a mechanism for small contributions.

For the next draft, tighten that definition and test new categories for **planning payment and contribution schedules around irregular income** and **coordination of recurring shared expenses**. On the mechanism side, review **subscription calendars with charge controls**, **automated cashback category selection**, and **shared savings goals with separate personal accounts**. These concepts are checks for a future revision. Keep a fresh sample for acceptance after making the changes.

## Evaluation of the cause and mechanism expansion

The expanded draft has 40 categories. It adds cause categories for schedules that fail to account for irregular receipts, recurring shared expenses, and missing adaptive contribution calculations. It adds mechanism categories for subscription controls, automated cashback selection, and a shared savings goal with separate personal accounts. The revised definition narrows the existing low-income category to lack of support for small contributions.

Twelve new excerpts were labelled before either taxonomy was run. The earlier 12 cases were retained as regression checks. On the fresh excerpts, the prior 34-category draft matched 7 of 12 reference decisions and the expanded draft matched 6 of 12. The expansion recovered both targeted positives for shared expenses but added false positives on loosely related causes and mechanisms. It matched 11 of the 12 regression decisions under the updated labels. These results do not support approving the expanded draft as tested.

A diagnostic run tightened four definitions and added a classifier instruction requiring explicit evidence for all required category features. This matched 11 of 12 on each of the two already reviewed sets. On the fresh set, it removed the false positive assignments and missed one valid recurring shared-payment cause. This reuses cases that informed the changes and serves as a debugging result. The guarded version remains an unapproved draft. Test it on additional works before paying for another full-pilot run. Include recurring shared-payment examples that mention new collections each month or limitations of one-off transfers to check the remaining recall gap.

Both runs together cost an estimated ₽3.9883. The tested drafts and row-level comparisons are stored with the restricted run 12 material.

## Same-evidence comparison by metric

The prior 34-category draft and guarded 40-category draft were compared on the same archived grounded evidence from four works. The comparison used the same DeepSeek model. The guarded arm used its candidate classification instructions as well as its revised categories.

| Metric | Source rows | Prior with a category | Guarded with a category |
|---|---:|---:|---:|
| Проблемы | 22 | 13 | 8 |
| Причины | 22 | 4 | 2 |
| Механики | 10 | 3 | 3 |

The mechanism totals come from a supplemental comparison of all ten mechanism rows. Four texts exceeded the previous 400-character filter but fit the provider byte budget. The worker now batches by complete request size and keeps untruncated source fields that fit. Redacted-field exclusions remain. Across the two mechanism arms, the guarded draft avoided labelling generic AI budgeting as an AI mission guide, and recognised the distinct shared-savings mechanism.

On eight pre-labelled checks from the same material, exact agreement rose from 5 to 8. This targeted check is separate from row coverage and is too small to estimate general accuracy. A follow-up review of the lost assignments found five problem rows and three cause rows that had categories in the prior arm only. These include random cashback labelled as unpredictable subscription charges, missing automatic savings labelled as weak budget visualisation, and benefit qualification thresholds labelled as age limits. All three prior-only cause rows were assigned to the narrow small-contribution category. The guarded version also found one new cause assignment for recurring shared payments. The dropped labels expose further coverage needs, including unpredictable reward mechanics, missing automatic saving, and minimum-spend or balance requirements. New categories for those gaps need validation on further works. The comparisons cost ₽6.7422 in total.

## Wider context and discovery

The classification worker can now attach the product type to problem records and the product type and stated problem to cause records. It keeps records with different same-row context separate. Mechanism records already use product type and uniqueness together. Discovery samples up to eight records per aspect, prioritising two recurring examples before seeking coverage across more works. A per-aspect input allowance keeps discovery requests bounded.

A live trial on 14 labelled excerpts compared the same guarded taxonomy and model with and without same-row context. The ten additional abstention checks improved from seven correct to eight. All four positive controls remained correct. Two age-limit false assignments remained with context. The trial cost ₽1.7282 across both arms, with ₽0.7772 for target text only and ₽0.9510 for target text plus context. This tests contextual interpretation on a small pilot slice. It does not measure the effect of the larger discovery sample across a new cohort.

The local UI suggested a ₽90 budget during this pilot. The administrator chooses and confirms the cap when starting a job. A scoped end-to-end rerun can compare whether the wider discovery sample improves category coverage while preserving the precision of the guarded definitions.

## Wider discovery on identical evidence

An isolated live comparison reused the same 42 verified rows from four pilot works and the same contextual classifier and topic checks. The change under test was the discovery sample. The original sampling method used 28 examples and produced 19 validated categories. The wider method used 47 examples and produced 20. Both arms classified the same 107 evidence records and generated full snapshots.

| Metric | Source rows | Unmatched with original sampling | Unmatched with wider sampling |
|---|---:|---:|---:|
| Сравнение банков · Типы продуктов | 22 | 12 | 7 |
| Сравнение банков · Проблемы | 22 | 16 | 11 |
| Сравнение банков · Причины | 22 | 14 | 7 |
| Новые продукты · Типы продуктов | 10 | 5 | 4 |
| Новые продукты · Механики | 10 | 5 | 6 |
| Акции · Условия участия | 10 | 6 | 2 |
| Акции · Выгоды | 10 | 5 | 0 |
| Акции · Каналы продвижения | 10 | 1 | 0 |
| Акции · Цели акций | 10 | 2 | 2 |

Unmatched classification records fell from 62 to 36. Unmatched row–metric cases fell from 66 to 39. The wider arm improved coverage in seven metrics, with a decline for mechanisms and no change for the fixed goals. It used some broader categories. For example, «Несоответствие условий продукта» absorbed a recurring group-payment cause but did not preserve the specific payment issue. In a pre-labelled family-savings example, the wider version used a generic «Накопительный счёт» mechanism where the original version specified family savings and separate balances. The broader catalogue therefore needs review for specificity before approval.

The first raw proposals failed validation. After the worker was updated to retain individually validated categories, retries accepted verified proposals and excluded two categories in the original arm and one in the wider arm. The worker preserves the source and aspect checks. Total estimated cost was ₽29.7375 including the initial attempts. Both snapshots passed validation and Excel and Word rendering checks. The restricted comparison artifact retains the outputs and frozen review notes. Production and the approved pilot archive were preserved.

## Curated additions from wider discovery

A 47-category draft preserves all 40 categories and definitions in the guarded taxonomy. Seven additions cover payment and transfer services, minimum spend or balance requirements for benefits, rewards for spending instead of savings, absence of automatic saving, spending-linked rewards as an explicit cause, a first-purchase requirement, and a free physical accessory. The broader proposals informed those definitions. Generic labels such as «Несоответствие условий продукта» were left out.

Both arms used the same Yandex model, guarded prompt and same-row context. The 47-category draft matched all nine cases chosen to exercise the new categories. The 40-category draft matched none of those nine exactly. Both arms matched all six existing controls. A second check used seven boundary excerpts from four other pilot teams. Both arms matched all seven, including distinguishing a first salary from a first purchase and a refund from a physical accessory. Total estimated spend was ₽5.4817.

The target cases were selected to check the new additions, and the boundary cases only cover the tested distinctions. The 47-category version is saved as a draft alongside the restricted evidence and comparisons. The full pinned comparison is recorded below.

## Full pinned 12-team comparison

Both arms read the same PDF and worksheet versions and classified the same 112 source rows. The curated taxonomy reduced unmatched classification records from 163 to 144 of 265, and unmatched row–metric cases from 173 to 153. Bank problems improved from 48 to 43 unmatched, and causes from 59 to 52. Mechanisms remained at 12 unmatched. Participation reproduced the original baseline for all 12 works.

The curated taxonomy produced 20 assignments to its seven new categories. A review of the target text found 10 clearly supported, eight unsupported and two ambiguous. Most unsupported cause assignments described rewards tied to purchases without the explicit saving comparison required by the definition. The automatic-saving category also absorbed generic automation and group payment examples. Review these boundaries before approving the taxonomy. Both reports rendered successfully in Excel and Word. Combined estimated spend was ₽76.5113, including shared recovery and retries, within the ₽90 cap. See the [handoff](REPORT_HANDOFF_2026-12-03.md) for artifact references.

## Revised 46-category draft

The restricted draft `report_run12_taxonomy_curated_revision_2026-12-03.json` has fingerprint
`90a76b51353a29f951b952429a3c092f`. It keeps the 47-category version as its parent, defers the
automatic-saving category, and tightens two definitions. A spending-linked cause requires the
cause itself to compare spending rewards with savings rewards. A benefit threshold requires an
explicit minimum spend or balance tied to eligibility. The amount may be unspecified if the
minimum itself is explicit. The other supported additions are carried forward.

Before approval, check the following on the pinned rows and then on examples from additional
works. These checks are proposed acceptance criteria. The revised draft still needs a classifier run.

| Metric | Proposed acceptance check |
|---|---|
| Bank problems | The two generic automation or group-payment cases stay outside automatic saving. Both ambiguous benefit-threshold cases require an explicit minimum in the target text. Preserve the supported threshold and spending-versus-saving problem. |
| Bank causes | The six purchase-reward cases without a savings comparison stay outside the spending-linked cause. The two explicit contrasts retain that cause. |
| Bank product types | Retain the three supported payment or transfer service assignments and verify that card, account and subscription examples keep their own types. |
| Promotion triggers and benefits | Retain the supported first purchase and both physical accessories. Verify that first salary, refunds and digital rewards stay outside those categories. |
| Other metrics | Reconcile changes in assignments and unmatched counts with the parent on the same pins, including new-product mechanisms. Review cited examples before using the draft beyond this pilot. |

## Paid replay of the revised draft

The replay used the pinned Yandex DeepSeek model and base classification prompt. All 12 PDF
hashes and the worksheet hash matched, and deterministic extraction reproduced the 73 grid
row links. Two targeted recovery requests yielded 13 source-verified rows. All 10 disputed
records matched their original evidence IDs.

| Check | Result |
|---|---:|
| Saved target cases, including expected abstention for the deferred automatic-saving category | 9/9 |
| Existing controls | 6/6 |
| Saved boundary cases | 7/7 |
| Previously unsupported pilot assignments excluded | 7/8 |
| Threshold assignments without an agreed reading excluded | 0/2 |

The spending-linked cause was still assigned to one of the six unsupported purchase-reward
records. Both ambiguous thresholds were still assigned. The 46-category version remains a
draft. These checks cover selected pilot records and do not estimate cohort-wide accuracy or
coverage.

Total estimated spend was ₽4.1495 of a ₽12 cap. Classification cost ₽1.9122 for the 22 saved
checks and ₽1.0951 for the 10 disputed cases. Recovery cost ₽1.1422. Restricted results are in
`report_run12_taxonomy_revision_replay_2026-12-03.json` and
`report_run12_taxonomy_disputed_replay_2026-12-03.json` under `_reqs/analytics/`.
Production input reads were read-only and the archived reports were preserved.

### Second revision and remaining cause boundary

The second 46-category revision, `cf3fcaf237cdda4c521258e5d18072ea`, made the text-only
evidence rule more explicit. In the threshold cases, monthly spending and balance were
mentioned without a stated minimum, and an unattractive rate at typical student balances
did not describe an eligibility threshold. The remaining disputed cause described salaries,
financial goals and weak incentives to save. The explicit contrast between spending rewards
and saving appeared in the separate problem field.

The second replay cost an estimated ₽3.2185. All 22 saved checks passed and nine of the 10
disputed labels were excluded. Both threshold cases cleared. The spending-linked cause was
still assigned in the case where the contrast appeared only in the problem field.

### Conservative 45-category candidate

The draft `4e07f95bf86b2952fbc0c98b2043e809` defers the spending-linked cause and keeps
the separate spending-versus-saving problem category. The cause-only check preserved both
existing controls. Six unsupported causes and the previously supported example were
unmatched. The supported example illustrates the coverage lost when the category is
deferred. This check cost an estimated ₽1.0642. The two follow-up checks totalled ₽4.2827,
bringing cumulative replay spend to ₽8.4322 of ₽12.

For the next validation, select previously unused works before examining model outputs.
Label examples that distinguish explicit benefit eligibility minima from ordinary balances,
purchase-related rewards from explicit comparisons with savings, and the same-row problem
from its stated cause. Record the expected category IDs and source excerpts before sending
the redacted excerpts to the classifier. Review false assignments and missed categories per
metric. Record the cause coverage gap separately. Use the same candidate definitions and
classifier instructions so the result can be compared with the pinned replay.

### Holdout validation · 2026-12-04

Twelve checks from five previously unused Run 12 works were labelled before classification.
The sample used verified grid rows and focused on bank-comparison problems and causes.
The conservative draft passed 10 of 12 checks. It misclassified a minimum opening
principal as a benefit eligibility threshold. It also left a generic high threshold for
a maximum rate unmatched, contrary to the initial label. Review found that the latter
source did not identify a minimum spend or a maintained balance. The original label and
result remain in the restricted record.

The revised 45-category candidate `aa6b931d91a5cd11e6bd9d94d39b80dc` explicitly excludes
opening principal and unspecified thresholds. It passed all 12 revised checks on the same
excerpts. One expected label was adjudicated after the first result and the category was
edited after that result. The second pass is a regression check on those excerpts. The
first pass is the independent holdout result. The omitted spending-linked cause remains
a deliberate coverage gap. No promotion or mechanism checks were in this sample.

Estimated spend was ₽1.5203 for the independent check and ₽1.5656 for the replay, for a
total of ₽3.0859 of ₽8. The restricted results are
`report_run12_taxonomy_holdout_replay_2026-12-03.json` and
`report_run12_taxonomy_holdout_adjudicated_2026-12-04.json`.
