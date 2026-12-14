import type { L, LL } from "./manualData";

export const reportManualTitle: L = { en: "Report manual", ru: "Инструкция по отчёту" };

export const reportManual: { title: L; text: LL; ordered?: boolean }[] = [
  {
    title: { en: "Generate a report", ru: "Как сформировать отчёт" },
    ordered: true,
    text: {
      en: [
        "For automatic analysis, select the run, review the ₽1,000 default total limit, and click «Запустить полный цикл». The worker continues when you close Report. Reopen it to see progress or resume a stopped stage. It selects recoverable tables within the budget, approves a validated category set, and saves the report.",
        "Select a grading run at the top of Analytics. The «Аналитический отчёт» section automatically opens the latest completed full-run report.",
        "For university and regional analytics, preview, save and activate a participant roster for that run in Settings → Participant rosters. Supported inputs are the questionnaire CSV and the championship workbook. Activate the office and university glossary in Settings → Report settings. Report itself uses the existing run and its Moodle worksheet.",
        "Select «Подготовить исходные данные», then «Извлечь таблицы». For a pilot, enter up to 15 team IDs before preparing. Leave the field blank for the whole run. Preparation pins the worksheet and PDF hashes. Extraction scans eligible works for table rows without calling a model. Unreadable works can still count under Participation. They do not contribute rows to the table rankings.",
        "If a table is difficult to read, use «Разбор сложных таблиц» and expand «Сложные случаи» under the batch progress. Select up to 20 slide–table candidates, inspect their redacted previews, set one batch budget, and confirm the paid Yandex requests. The batch totals accepted and rejected rows and shows the verified values for each candidate. They feed the next draft or report.",
        "For a quick report, select «Сформировать черновик». The draft uses verified rows and exact aliases for known product types. For a semantic report, approve categories and run classification as described below.",
        "Download Excel or Word from the current report. When a full-run semantic job completes, Analytics opens the newly saved report.",
        "«КПЭ охвата» counts each verified row once when at least one primary metric is matched, and each work once when it includes such a row. Its work denominator includes the full run. Both downloads include these KPIs. Administrators can expand the detailed diagnostics below the rankings.",
      ],
      ru: [
        "Для автоматического анализа выберите запуск, проверьте общий лимит (по умолчанию 1 000 ₽) и нажмите «Запустить полный цикл». Обработка продолжается после закрытия Report. Откройте вкладку снова, чтобы проверить ход или продолжить остановившийся этап. Система выберет сложные таблицы в пределах бюджета, утвердит проверенные категории и сохранит отчёт.",
        "Выберите запуск в поле Run вверху вкладки Analytics. Раздел «Аналитический отчёт» автоматически откроет последний готовый отчёт по всей проверке.",
        "Для статистики по вузам и регионам откройте Settings → Participant rosters, проверьте, сохраните и активируйте реестр для этого запуска. Можно использовать CSV анкеты и книгу чемпионата. В Settings → Report settings активируйте справочник вузов и офисов. Вкладка Report использует данные существующего запуска и его ведомость Moodle.",
        "Нажмите «Подготовить исходные данные», затем «Извлечь таблицы». Для пилота укажите до 15 идентификаторов команд перед подготовкой. Пустое поле включает весь запуск. При подготовке фиксируются хеши ведомости и PDF. Извлечение ищет строки таблиц в подходящих работах без обращения к модели. Нечитаемые работы могут учитываться в разделе «Участие». В рейтинги по таблицам их строки не входят.",
        "Для сложной таблицы в блоке «Разбор сложных таблиц» раскройте «Сложные случаи» под индикатором прогресса. Выберите до 20 сочетаний слайда и таблицы, проверьте обезличенный текст, задайте общий лимит и подтвердите платные запросы в Yandex. Пакет показывает итог по принятым и отклонённым строкам, а также проверенные значения по каждому кандидату. Они попадут в следующий черновик или отчёт.",
        "Для быстрого отчёта нажмите «Сформировать черновик». Он использует проверенные строки и определяет известные типы продуктов по точным соответствиям. Для анализа по смыслу утвердите категории и запустите классификацию.",
        "Скачайте Excel или Word для текущего отчёта. После завершения классификации всей проверки Analytics откроет новый отчёт.",
        "«КПЭ охвата» учитывает строку один раз при совпадении хотя бы по одному основному показателю. Работа засчитывается, если в ней есть хотя бы одна такая строка. Доля работ рассчитана от всего запуска. Эти КПЭ есть в обеих выгрузках. Администратор может раскрыть детальную диагностику под рейтингами.",
      ],
    },
  },
  {
    title: { en: "How semantic analytics works", ru: "Как работает семантическая аналитика" },
    text: {
      en: [
        "Semantic classification groups differently worded answers by meaning. For example, «деньги возвращаются за покупки» and «начисляется кешбэк по карте» can both count under «Кешбэк». This lets you compare recurring problems, causes, product ideas and promotion benefits across submissions.",
        "In «Формирование категорий», set a ruble budget and start discovery. Yandex proposes categories from a redacted sample of up to eight rows per aspect and checks for gaps. Review the categories. Use «Редактировать категории» to rename, add, remove or merge them and edit definitions. Save the new version, then select «Утвердить категории». Earlier versions remain available. For comparable runs, use «Скопировать категории» to copy an approved version, then review and approve the copy.",
        "In «Классификация по смыслу», set a separate budget and start the job. The model assigns one or more approved categories for each supported aspect or leaves a record unmatched. Fedlab validates the category IDs and calculates counts and percentages in code.",
        "«Несопоставленные показатели» suggests a main topic and up to two additional topics for an unmatched case with usable text. For example, «Разделение оплаты» may describe a proposal to split a purchase among friends. Above the expandable table and metric groups, compare represented works with the run total. The row counter counts distinct rows, including missing fields. «Unmatched row–metric pairs» counts each row once per unmatched metric. «Unmatched pairs with a suggested topic» counts pairs with at least one suggestion. Work and row shares use the total works and rows respectively. Pair shares use the total number of checked row–metric pairs. Expand a row to see the slide, quotation and technical row identifier. Suggested topics are review material and stay outside the category totals.",
        "The panel shows progress and the amount charged or reserved against the cap. After a budget stop, increase the cap and resume. Completed batches are reused. Choose one Yandex model for all Report stages under Settings → Models → Analytics and publish prompt versions under Settings → Prompts → Analytics. Each queued job records its model and prompt versions.",
      ],
      ru: [
        "Классификация по смыслу объединяет ответы с разными формулировками. Например, «деньги возвращаются за покупки» и «начисляется кешбэк по карте» могут попасть в категорию «Кешбэк». Так можно сравнить, какие проблемы, причины, идеи продуктов и выгоды акций повторяются в работах.",
        "В блоке «Формирование категорий» задайте лимит в рублях и запустите подбор. Yandex предлагает категории по обезличенной выборке до восьми строк на показатель и проверяет, каких категорий не хватает. Проверьте категории. В «Редактировать категории» можно менять названия и определения, добавлять, удалять и объединять категории. Сохраните новую версию, затем нажмите «Утвердить категории». Прежние версии остаются доступны. Для сопоставимых запусков нажмите «Скопировать категории», затем проверьте и утвердите копию.",
        "В блоке «Классификация по смыслу» задайте отдельный лимит и запустите задачу. Модель присваивает записи одну или несколько утверждённых категорий по соответствующему показателю либо оставляет запись несопоставленной. Fedlab проверяет идентификаторы категорий и рассчитывает числа и доли программно.",
        "В разделе «Несопоставленные показатели» для доступного текста предлагаются основная тема и до двух дополнительных. Например, предложение разделить покупку между друзьями может получить тему «Разделение оплаты». Счётчики работ и строк учитывают каждую работу и строку один раз, включая случаи с пустым полем. «Несопоставленные пары „строка × показатель“» считает строку отдельно по каждому несопоставленному показателю. «Несопоставленные пары с предложенной темой» считает пары, для которых предложена хотя бы одна тема. Доли работ и строк рассчитаны от их общего числа, доли пар — от общего числа проверяемых пар. Раскройте таблицу, показатель и строку, чтобы увидеть слайд, цитату и технический идентификатор. Предложенные темы предназначены для проверки и не входят в итоговые показатели категорий.",
        "Панель показывает ход обработки и сумму, потраченную или зарезервированную в пределах лимита. После остановки по бюджету увеличьте лимит и продолжите обработку. Готовые пакеты используются повторно. Одна модель Yandex для всех этапов отчёта выбирается в Settings → Models → Analytics, версии промптов публикуются в Settings → Prompts → Analytics. В задаче фиксируются модель и версия промпта.",
      ],
    },
  },
  {
    title: { en: "Participation by university and region", ru: "Участие по вузам и регионам" },
    text: {
      en: [
        "«Участие» shows teams, works, and distinct participants linked to teams through the Moodle worksheet. The participant roster supplies university affiliations. The university table shows participants and teams. Region and federal district tables also show represented universities and works.",
        "Regions follow the VTB office assigned to the university in the glossary. For example, if both Altai State University and Gorno-Altaisk State University are assigned to РОО «Барнаульский», both count in Altai Krai. Districts follow the office region mapping. The vertical coverage chart shows participants with and without a mapped office region.",
        "If a team includes students from several universities or regions, the team can appear once in each applicable row. The same applies to works in the geographic breakdown. The sum of those rows can exceed the run total. Unmapped affiliations remain visible in the coverage figures.",
      ],
      ru: [
        "Раздел «Участие» показывает команды, работы и уникальных участников, связанных с командами по ведомости Moodle. Вуз участника берётся из реестра. В таблице вузов указаны участники и команды, а в таблицах регионов и федеральных округов также указаны работы и представленные вузы.",
        "Регион определяется по офису ВТБ, закреплённому за вузом в справочнике. Например, если Алтайский государственный университет и Горно-Алтайский государственный университет закреплены за РОО «Барнаульский», оба учитываются в Алтайском крае. Федеральный округ определяется по региону офиса. Столбчатая диаграмма охвата показывает участников с сопоставленным регионом и без него.",
        "Команда с участниками из нескольких вузов или регионов может учитываться по одному разу в каждой соответствующей строке. В географической разбивке это относится и к работам. Сумма строк может превышать итог по запуску. Пробелы в привязке отражаются в показателях охвата.",
      ],
    },
  },
  {
    title: { en: "How to read table analytics", ru: "Как читать аналитику таблиц" },
    text: {
      en: [
        "Table 1 compares banks by product type, problem and cause, including problems observed only at a particular bank in the selected evidence. Table 2 describes new VTB products by product type and mechanism, with the age bands 14–17, 18–22 and 23–25. Table 3 describes promotions by participation trigger, benefit, channel and goal.",
        "Top-five charts summarise the leading categories. Choose «Показатель» to open the full ranking for a metric or subgroup. The share is the number of rows carrying that category divided by all rows in that group, including unmatched rows. A row can have multiple categories, so the percentages can add up to more than 100%.",
        "«Без категории» counts verified rows without a category for the selected metric. For example, a row can have a debit card category and an empty problem field. The metric coverage sheet shows distinct rows with a category and the sum of category counts. A row with two categories contributes once to the first number and twice to the second.",
        "«Охват извлечения» counts works separately for each table. The total without verified rows includes unreadable works, scan errors and other cases, such as a missing table or rows awaiting further review. «Охват полей» counts missing and protected values within the verified rows of each table.",
      ],
      ru: [
        "Таблица 1 сравнивает банки по типам продуктов, проблемам и причинам, в том числе показывает проблемы, встречающиеся в выбранных данных только у одного банка. Таблица 2 описывает новые продукты ВТБ по типам и механизмам, с разбивкой по возрасту 14–17, 18–22 и 23–25 лет. Таблица 3 описывает акции по условиям участия, выгодам, каналам и целям.",
        "Диаграммы «Топ‑5» показывают ведущие категории. В поле «Показатель» выберите полный рейтинг для метрики или подгруппы. Доля рассчитывается как число строк с категорией, делённое на число всех строк в группе, включая несопоставленные. Строка может относиться к нескольким категориям, поэтому сумма долей может превышать 100%.",
        "«Без категории» — число проверенных строк без категории по выбранному показателю. Например, у строки может быть категория «Дебетовая карта» и пустое поле «Проблема». Вкладка «Охват показателей» показывает отдельно число уникальных строк с категорией и сумму по категориям. Строка с двумя категориями входит в первое число один раз, во второе — дважды.",
        "«Охват извлечения» считает работы отдельно для каждой таблицы. В итог «Без проверенных строк» входят нечитаемые работы, ошибки разбора и прочие случаи, например отсутствие таблицы или строки, оставшиеся на дополнительный разбор. «Охват полей» показывает пустые и скрытые значения внутри проверенных строк каждой таблицы.",
      ],
    },
  },
];
