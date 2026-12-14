"""Render the same Report snapshot as Russian-language XLSX and DOCX files."""

from collections import Counter
from pathlib import Path
from textwrap import wrap
from typing import BinaryIO

from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.report.metrics import row_match_coverage
from core.report.unresolved import unresolved_coverage

_LABELS = {
    "benchmark": "Таблица 1 · Сравнение банков", "ideas": "Таблица 2 · Новые продукты",
    "promotions": "Таблица 3 · Акции", "by_bank": "По банкам", "problems": "Проблемы",
    "causes": "Причины", "product_types": "Типы продуктов", "causes_by_problem": "Причины по проблемам",
    "causes_by_product": "Причины по типам продуктов", "product_types_by_age": "Типы продуктов по возрасту",
    "mechanisms": "Механики", "triggers": "Условия участия", "benefits": "Выгоды",
    "channels": "Каналы продвижения", "goals": "Цели акций", "vtb": "ВТБ", "sber": "Сбер",
    "alfa": "Альфа-Банк", "ozon": "Озон Банк", "yandex": "Яндекс Банк",
    "acquire": "Привлечение новых клиентов", "retain": "Удержание существующих клиентов",
    "increase_frequency": "Повышение частоты использования продукта",
}

_UNMATCHED = (
    "Строки без категории уже включены в проверенные строки таблицы. Для выбранного показателя "
    "ни одна утверждённая категория не была присвоена. Причиной может быть пустое или скрытое поле, "
    "недостаточно конкретная формулировка или отсутствие подходящей категории. "
    "Например, строка с распознанной дебетовой картой и пустым полем «Проблема» засчитывается по типу продукта."
)
_ASSIGNMENTS = (
    "При наличии нескольких категорий строка учитывается в каждой из них. Сумма по категориям "
    "показывает число присвоений и может превышать число уникальных строк с категорией. "
    "Сумма долей по категориям может превышать 100%."
)
_EXTRACTION = (
    "Охват извлечения считается в работах отдельно для каждой таблицы. «Без проверенных строк, всего» "
    "включает нечитаемые работы, ошибки разбора и прочие случаи. В прочих случаях таблица могла "
    "отсутствовать, её строки могли не пройти проверку по источнику или остаться на дополнительный разбор. "
    "Работа со строками в одной таблице может оказаться без строк в другой."
)
_FIELDS_COVERAGE = (
    "Охват полей считается отдельно по каждой колонке среди проверенных строк. «Пустых» показывает строки, "
    "для которых в отчёте нет извлечённого значения. «Скрытых» показывает строки, где часть текста или всё "
    "значение заменены меткой защиты данных. Например, строка с пустой «Проблемой» может иметь заполненную «Причину»."
)
_METHOD = [
    _UNMATCHED,
    "Доля категории = число строк с категорией ÷ все строки в соответствующей группе × 100%. "
    "Несопоставленные строки входят в знаменатель. Группа может охватывать всю таблицу, отдельный банк, "
    "возрастной сегмент или другую подгруппу, указанную в показателе.",
    _ASSIGNMENTS,
    "Запись классификации — отдельное решение по виду показателя. Исходная строка может дать несколько "
    "таких записей, а одинаковые формулировки объединяются. Поэтому число несопоставленных записей "
    "классификации нельзя считать числом несопоставленных строк таблицы.",
    "Регион определяется по закреплённому за вузом офису ВТБ (РОО/БГ). Команды с участниками "
    "из разных регионов могут учитываться в каждом соответствующем регионе.",
]

_TOPIC_STATUSES = {
    "topics": "Есть предварительные темы",
    "unclear": "Недостаточно данных для темы",
    "missing_source": "Исходное значение отсутствует",
    "not_assessed": "Тема не подтверждена",
}
_FIELDS = {
    "bank": "Банк", "product_type": "Тип продукта", "problem": "Проблема", "cause": "Причина",
    "age": "Возраст", "uniqueness": "Уникальность продукта", "promotion": "Суть акции",
    "channel": "Канал", "goal": "Цель",
}
_EXCLUSION_REASONS = {
    "new_product_columns": "Колонки таблицы новых продуктов",
    "benchmark_columns": "Колонки таблицы сравнения банков",
    "promotion_columns": "Колонки таблицы акций",
    "summary_reference": "Выводы или связки со ссылками на исходные таблицы",
    "aggregated_comparison": "Обобщены несколько продуктов и причин",
}
_REVIEW_REASONS = {
    "feature_only": "Описана функция продукта", "downstream_effect": "Описано последствие",
    "desired_result_only": "Описан желаемый результат", "protected_source": "Исходное значение скрыто",
    "balance_calculation_without_threshold": "Описан расчёт без порога",
    "nonfinancial_threshold": "Описан нефинансовый барьер",
    "activation_without_lock": "Описана активация без ограничения замены",
    "random_category_is_separate": "Описан случайный выбор категории",
}


def _rankings(node, path=()):
    if "ranking" in node and "denominator" in node:
        yield path, node
        return
    for key, value in node.items():
        if isinstance(value, dict):
            yield from _rankings(value, (*path, key))


def _unresolved_count(metric: dict) -> int:
    if "unresolved_count" in metric:
        return metric["unresolved_count"]
    return len(metric["unresolved_row_ids"])


def _report_status(snapshot: dict) -> str:
    if snapshot.get("status") == "results" or snapshot["source"].get("finalized_from_snapshot"):
        return "Готовый отчёт"
    return "Внутренний черновик"


def _report_data(snapshot: dict) -> tuple[dict, dict]:
    source, participation, classified = (snapshot[key] for key in ("source", "participation", "classification"))
    labels = {**_LABELS, **{category["id"]: category["name"] for category in snapshot["taxonomy"]["categories"]}}
    definitions = {category["id"]: category.get("definition", "") for category in snapshot["taxonomy"]["categories"]}
    overview = [
        ("Статус", _report_status(snapshot)), ("Идентификатор снимка", snapshot["snapshot_id"]),
        ("Номер проверки", source["run_id"]), ("Команды в выборке отчёта", participation["teams"]),
        ("Представленные работы", participation["works"]),
        ("Участники, сопоставленные с ведомостью", participation["coverage"]["distinct_linked_students"]),
        ("Участники с определённым регионом офиса", participation["coverage"]["students_with_office_region"]),
        ("Наименования вузов", len(participation["university_labels"])),
        ("Регионы офисов", len(participation["regions"])),
        ("Федеральные округа", len(participation["federal_districts"])),
        ("Работы с проверенными строками таблиц", source["evidence_works"]),
        ("Строки, включённые в анализ таблиц", source["evidence_rows"]),
        ("Записи классификации", classified["expected"]),
        ("Несопоставленные записи классификации", classified["unresolved"]),
    ]
    if source.get("pilot_team_ids"):
        overview.append(("Пилотная выборка", len(source["pilot_team_ids"])))
    if "holdout_exact" in source and "holdout_total" in source:
        overview.append(("Точные совпадения на контрольной выборке", f'{source["holdout_exact"]} из {source["holdout_total"]}'))
    if source.get("classification_mode") == "exact_aliases":
        overview.append(("Классификация", "По точным соответствиям; остальные формулировки не сопоставлены"))
    if source.get("classification_mode") == "semantic":
        overview.append(("Классификация", "По смыслу с утверждёнными категориями"))
        if source.get("taxonomy_job_id"):
            overview.append(("Версия утверждённых категорий", source["taxonomy_job_id"]))
    if source.get("participation_basis") in {"worksheet_only", "inventory_only"}:
        status = ("Нет данных о составах команд в ведомости Moodle" if source.get("roster_version")
                  else "Версия реестра вузов не подключена")
        overview.append(("Сведения о вузах", status))
    if source.get("roster_version"):
        overview.append(("Версия реестра участников", source["roster_version"]))
    if source.get("glossary_version"):
        overview.append(("Версия справочника вузов и офисов", source["glossary_version"]))
    elif source.get("participation_basis") in {"worksheet_universities", "worksheet_roster"}:
        overview.append(("Привязка регионов", "Версия справочника офисов не активирована"))
    rankings, coverage = [], []
    for path, metric in _rankings(snapshot["table_metrics"]):
        title = " / ".join(labels.get(part, part) for part in path)
        unresolved = _unresolved_count(metric)
        unmatched_source = metric.get("unmatched_source", {})
        coverage.append((title, metric["denominator"], metric["denominator"] - unresolved, unresolved,
                         sum(row["count"] for row in metric["ranking"]),
                         *(unmatched_source.get(key) for key in ("missing", "protected", "with_text"))))
        for row in metric["ranking"]:
            share = row["share_pct"]
            rankings.append((title, row["rank"], labels[row["id"]], definitions.get(row["id"], ""), row["count"], metric["denominator"],
                             share / 100 if share is not None else None, unresolved))
    example = snapshot["table_metrics"]["benchmark"]["product_types"]
    method = list(_METHOD)
    if example["ranking"]:
        first = example["ranking"][0]
        share = f'{first["share_pct"]:.2f}'.replace(".", ",")
        method.append(f'Пример расчёта. «{labels[first["id"]]}» отмечена в {first["count"]} из '
                      f'{example["denominator"]} строк сравнения банков. Доля составляет {share} %. '
                      f'Тип продукта не определён для {_unresolved_count(example)} строк.')
    sheets = {
        "Сводка": (("Показатель", "Значение"), overview),
        "Методика": (("Как читать отчёт",), [(line,) for line in method]),
        "Вузы": (("Вуз", "Команды", "Участники"),
                 [(row["label"], row["teams"], row["students"]) for row in participation["university_labels"]]),
        "Регионы офисов": (("Регион", "Команды", "Работы", "Вузы", "Участники"),
                           [tuple(row[key] for key in ("region", "teams", "works", "universities", "students"))
                            for row in participation["regions"]]),
        "Федеральные округа": (("Федеральный округ", "Команды", "Работы", "Вузы", "Участники"),
                              [tuple(row[key] for key in ("district", "teams", "works", "universities", "students"))
                               for row in participation["federal_districts"]]),
        "Рейтинги": (("Показатель", "Место", "Категория", "Определение", "Строк в этой категории", "Всего строк в группе",
                      "Доля строк в группе", "Строк без категории по показателю"), rankings),
        "Охват показателей": (("Показатель", "Всего строк", "Уникальных строк с категорией",
                               "Строк без категории", "Сумма по категориям",
                               "Без категории · поле пустое", "Без категории · поле скрыто",
                               "Без категории · текст доступен"), coverage),
    }
    problems = snapshot["table_metrics"]["benchmark"].get("problems")
    if problems and problems["denominator"]:
        total, unmatched = problems["denominator"], _unresolved_count(problems)
        matched = total - unmatched
        assignments = sum(row["count"] for row in problems["ranking"])
        method.append(f"Пример по проблемам в Таблице 1. Из {total} строк категория проблемы есть у {matched} "
                      f"уникальных строк, а у {unmatched} её нет. Сумма по категориям составляет {assignments}. "
                      "Каждая строка с несколькими категориями входит в эту сумму несколько раз.")
        if source_counts := problems.get("unmatched_source"):
            method.append(f"Из {unmatched} строк без категории проблемы у {source_counts['missing']} поле пустое, "
                          f"у {source_counts['protected']} в поле есть скрытый текст, "
                          f"у {source_counts['with_text']} текст доступен. "
                          "Последнее число показывает наличие текста. Достаточность описания для выбора категории оценивается отдельно.")
    matches = snapshot.get("row_match_coverage") or row_match_coverage(
        snapshot["table_metrics"], works_total=participation["works"], evidence_links=snapshot.get("evidence_links", ()),
    )
    if matches:
        method.append("Строка входит в минимальный охват, если она сопоставлена хотя бы по одному основному показателю. "
                      "Работа засчитывается, если в ней есть хотя бы одна такая строка. "
                      "Знаменатели включают все проверенные строки и все работы запуска соответственно. "
                      "Предварительные темы в расчёт не входят.")
        indicators = []
        if works := matches.get("works"):
            indicators.extend([
                ("Работы с хотя бы одним попаданием", works["matched"], works["total"]),
                ("Работы без единого попадания", works["unmatched"], works["total"]),
            ])
        rows = matches["overall"]
        indicators.extend([
            ("Строки с хотя бы одним попаданием", rows["matched"], rows["rows"]),
            ("Строки без единого попадания", rows["unmatched"], rows["rows"]),
        ])
        sheets["КПЭ охвата"] = (
            ("Показатель", "Количество", "Знаменатель", "Доля"),
            [(name, count, total, count / total if total else None) for name, count, total in indicators],
        )
        groups = [("Все таблицы", matches["overall"]), *[(labels[group], item) for group, item in matches["tables"].items()],
                  *[(labels[bank], item) for bank, item in matches["by_bank"].items()]]
        sheets["Минимальный охват"] = (
            ("Группа", "Всего строк", "Сопоставлены хотя бы раз", "Без совпадений", "Охват"),
            [(name, item["rows"], item["matched"], item["unmatched"],
              item["matched"] / item["rows"] if item["rows"] else None) for name, item in groups],
        )
    if evidence := snapshot.get("evidence_coverage"):
        overview.append(("Кандидаты на дополнительный разбор", evidence["deferred_recovery_candidates"]))
        method.extend((_EXTRACTION, _FIELDS_COVERAGE))
        method.append("Проверенные исключения удалены из знаменателей. Сохранившиеся строки с пустыми и скрытыми "
                      "полями входят в знаменатели. Кандидат на дополнительный разбор — сочетание работы, слайда "
                      "и таблицы. Количество кандидатов не равно числу пропущенных строк.")
        data = evidence["tables"]
        sheets["Охват извлечения"] = (
            ("Таблица", "Всего работ", "Работ с проверенными строками", "Без проверенных строк, всего",
             "Из них нечитаемых", "Из них с ошибкой разбора", "Из них прочие случаи",
             "Строк в рейтингах", "Исключено строк", "Восстановлено строк"),
            [(labels[group], item["works_total"], item["works_by_status"]["partial"] + item["works_by_status"]["complete"],
              item["works_total"] - item["works_by_status"]["partial"] - item["works_by_status"]["complete"],
              item["works_by_status"]["unreadable"], item["works_by_status"]["invalid"],
              item["works_by_status"]["not_reviewed"] + item["works_by_status"]["missing"],
              item["rows"], item["excluded"],
              item.get("restored", 0))
             for group, item in data.items()],
        )
        sheets["Охват полей"] = (
            ("Таблица", "Исходное поле", "Проверенных строк", "Пустых", "Скрытых", "С доступным текстом"),
            [(labels[group], _FIELDS[field], item["rows"], counts["missing"], counts["protected"],
              item["rows"] - counts["missing"] - counts["protected"])
             for group, item in data.items() for field, counts in item["fields"].items()],
        )
        example_counts, evidence_examples = [], []
        for path, metric in _rankings(snapshot["table_metrics"]):
            if len(path) != 2:
                continue
            title = " / ".join(labels[part] for part in path)
            for entry in metric["ranking"]:
                if "example_count" in entry:
                    name = labels[entry["id"]]
                    example_counts.append((title, name, entry["example_count"], entry["available_examples"]))
                    evidence_examples.extend((title, name, example["team_id"], example["slide"],
                                              example["row_id"], example.get("product_type", ""), example["text"])
                                             for example in entry.get("examples", ()))
        if example_counts:
            sheets["Охват примеров"] = (("Показатель", "Категория", "Отобрано", "Доступно"), example_counts)
        if evidence_examples:
            sheets["Примеры категорий"] = (
                ("Показатель", "Категория", "Команда", "Слайд", "Строка", "Тип продукта", "Фрагмент источника"),
                evidence_examples,
            )
    if exclusions := snapshot.get("evidence_exclusions"):
        sheets["Исключённые строки"] = (
            ("Таблица", "Команда", "Слайд", "Строка", "Причина исключения"),
            [(row["table"], row["team_id"], row["slide"], row["row_id"], _EXCLUSION_REASONS[row["reason"]])
             for row in exclusions],
        )
    mechanisms = sorted(snapshot["table_metrics"]["ideas"]["mechanisms"]["ranking"],
                        key=lambda row: (-row.get("work_count", 0), labels[row["id"]]))
    if any("work_count" in row for row in mechanisms):
        sheets["Механики новых продуктов"] = (
            ("Категория", "Определение", "Механики", "Работ с категорией", "Продуктов с категорией"),
            [(labels[row["id"]], definitions[row["id"]], "\n".join(row["mechanisms"]), row["work_count"], row["count"])
             for row in mechanisms],
        )
        examples = [(labels[row["id"]], example["row_id"], "Да" if rank <= 5 else "", example["text"])
                    for row in mechanisms for rank, example in enumerate(row.get("examples", ()), start=1)]
        if examples and "Примеры категорий" not in sheets:
            sheets["Примеры механик"] = (("Категория", "Строка", "Показательный", "Уникальность продукта"), examples)
    if "mechanism_decisions" in snapshot:
        reasons = {
            "matched": "Функция подтверждена", "category_gap": "Нет подходящей категории",
            "ambiguous": "Основная функция неоднозначна", "insufficient_evidence": "Функция не описана",
            "missing_source": "Поле отсутствует", "protected_source": "Текст скрыт",
            "not_processed": "Решение не получено",
        }
        teams = {link["row_id"]: link["team_id"] for link in snapshot.get("evidence_links", ())}
        sheets["Основания по механикам"] = (
            ("Строка", "Команда", "Слайд", "Категория", "Основание", "Цитата"),
            [(item["row_id"], teams.get(item["row_id"]), item["slide"], labels.get(item["category_id"], ""),
              reasons[item["reason"]], item["quote"]) for item in snapshot["mechanism_decisions"]],
        )
    exclusive = []
    for bank, data in snapshot["table_metrics"]["benchmark"].get("by_bank", {}).items():
        ids = data.get("exclusive_problem_ids", [])
        names = sorted(labels[category] for category in ids)
        problems = data["problems"]
        exclusive.append((labels[bank], problems["denominator"], _unresolved_count(problems),
                          ", ".join(names) or "—"))
    if exclusive:
        sheets["Проблемы одного банка"] = (
            ("Банк", "Всего строк", "Без категории проблемы", "Категории, отмеченные только у этого банка"),
            exclusive,
        )
        method.append("Проблемы одного банка — категории, отмеченные только у этого банка в проверенных "
                      "строках отчёта. Список приводится без ранжирования и зависит от охвата по банкам.")
    if "unresolved_topics" in snapshot:
        diagnostics = []
        frequencies: Counter[tuple[str, str]] = Counter()
        for case in snapshot["unresolved_topics"]["cases"]:
            metric = f'{labels[case["group"]]} / {labels[case["metric"]]}'
            topics = case["topics"]
            for topic in topics:
                frequencies[metric, topic["topic"]] += 1
            diagnostics.append((
                metric, case["row_id"], _REVIEW_REASONS.get(case.get("review_reason"), _TOPIC_STATUSES[case["status"]]),
                topics[0]["topic"] if topics else "—",
                " · ".join(topic["topic"] for topic in topics[1:]) or "—",
                " · ".join(f'Слайд {topic["slide"]}: «{" ".join(topic["quote"].split())}»'
                           for topic in topics) or "—",
            ))
        method.append(
            "Неструктурированные темы — предварительные предложения для проверки. "
            "Они не входят в рейтинги и не меняют доли. Одна строка может иметь несколько тем "
            "или учитываться по нескольким показателям."
        )
        sheets["Неструктурированные темы"] = (
            ("Показатель", "Идентификатор строки", "Результат", "Основная тема", "Дополнительные темы",
             "Фрагменты источника"), diagnostics,
        )
        sheets["Сводка по темам"] = (
            ("Показатель", "Предварительная тема", "Строк с темой"),
            [(metric, topic, count) for (metric, topic), count in
             sorted(frequencies.items(), key=lambda item: (-item[1], item[0]))],
        )
        coverage = unresolved_coverage(snapshot)
        indicators = {
            "works": "Работы хотя бы с одним несопоставлением",
            "rows": "Строки хотя бы с одним несопоставлением",
            "pairs": "Несопоставленные пары «строка × показатель»",
            "pairs_with_topics": "Несопоставленные пары с предложенной темой",
            "rows_with_topics": "Строки с предложенной темой",
        }
        values = []
        for key, title in indicators.items():
            count, total = coverage[key]["count"], coverage[key]["total"]
            detail = ""
            if key == "works" and coverage["missing_source_rows"]:
                detail = (f'Нижняя граница. Строк без связи с работой: {coverage["missing_source_rows"]}.'
                          if count else "Связь с работами не определена.")
            ratio = count / total if total and count <= total and not (detail and not count) else None
            values.append((title, count, total, ratio, detail))
        sheets["Несопоставленные показатели"] = (
            ("Показатель", "Количество", "Знаменатель", "Доля", "Примечание"), values,
        )
    sheets["Методика"] = (("Как читать отчёт",), [(line,) for line in method])
    return sheets, labels


def validate_export_data(snapshot: dict) -> None:
    _report_data(snapshot)
    for section, key in (("benchmark", "product_types"), ("ideas", "mechanisms"), ("promotions", "benefits")):
        metric = snapshot["table_metrics"][section][key]
        if not isinstance(metric["ranking"], list) or not isinstance(metric["unresolved_row_ids"], list):
            raise ValueError("Report metric is incomplete")
        if type(metric["denominator"]) is not int or metric["denominator"] < 0:
            raise ValueError("Invalid report metric denominator")


def export_xlsx(snapshot: dict, path: Path | BinaryIO) -> None:
    sheets, _ = _report_data(snapshot)
    book = Workbook()
    book.remove(book.active)
    for title, (headers, rows) in sheets.items():
        sheet = book.create_sheet(title)
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
            if title == "Рейтинги":
                sheet.cell(sheet.max_row, 7).number_format = "0.00%"
            if title == "Минимальный охват":
                sheet.cell(sheet.max_row, 5).number_format = "0.00%"
            if title in {"КПЭ охвата", "Несопоставленные показатели"}:
                sheet.cell(sheet.max_row, 4).number_format = "0.00%"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="174A76")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[1].height = 30
        notes = {
            "Рейтинги": {8: _UNMATCHED},
            "Охват показателей": {4: _UNMATCHED, 5: _ASSIGNMENTS},
            "Охват извлечения": {4: _EXTRACTION},
            "Охват полей": {4: _FIELDS_COVERAGE, 5: _FIELDS_COVERAGE},
        }
        for column, note in notes.get(title, {}).items():
            sheet.cell(1, column).comment = Comment(note, "Fedlab")
        if title in {"Рейтинги", "Охват показателей", "Охват извлечения", "Охват полей"}:
            sheet.row_dimensions[1].height = 44
        sheet.freeze_panes = "A2"
        if title != "Методика":
            sheet.auto_filter.ref = sheet.dimensions
        for index, column in enumerate(sheet.columns, start=1):
            content_width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[get_column_letter(index)].width = min(72, content_width + 5)
        if title == "Методика":
            for row in sheet.iter_rows(min_row=2, max_col=1):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
                sheet.row_dimensions[row[0].row].height = 15 * (1 + len(wrap(row[0].value, 68)))
        if title in {"Неструктурированные темы", "Рейтинги", "Механики новых продуктов", "Примеры механик",
                     "Основания по механикам", "Примеры категорий", "Исключённые строки"}:
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
    book.save(path)


def export_docx(snapshot: dict, path: Path | BinaryIO) -> None:
    sheets, labels = _report_data(snapshot)
    doc = Document()
    for name, size in (("Normal", 10), ("Title", 16), ("Heading 1", 14)):
        style = doc.styles[name]
        style.font.name = "Arial"
        style.font.size = Pt(size)
    doc.add_heading("Аналитический отчёт" if snapshot["source"].get("classification_mode") in {"exact_aliases", "semantic"}
                    else "Пилотный аналитический отчёт", 0)
    doc.add_paragraph(f"{_report_status(snapshot)} · Федеральная лаборатория бизнес-решений")

    def add_table(title, headers, rows):
        doc.add_heading(title, 1)
        table = doc.add_table(rows=1, cols=len(headers))
        table.style = "Light Shading Accent 1"
        header_properties = table.rows[0]._tr.get_or_add_trPr()
        header_properties.append(OxmlElement("w:cantSplit"))
        header_properties.append(OxmlElement("w:tblHeader"))
        for cell, value in zip(table.rows[0].cells, headers, strict=True):
            cell.text = value
        for row in rows:
            for cell, value in zip(table.add_row().cells, row, strict=True):
                cell.text = str(value) if value is not None else "—"

    if "КПЭ охвата" in sheets:
        headers, rows = sheets["КПЭ охвата"]
        add_table("КПЭ охвата", headers, [
            (title, count, total, f"{ratio:.2%}".replace(".", ",") if ratio is not None else "—")
            for title, count, total, ratio in rows
        ])
    for title in ("Сводка", "Методика", "Вузы", "Регионы офисов", "Федеральные округа"):
        headers, rows = sheets[title]
        if title == "Методика":
            doc.add_heading(title, 1)
            for (text,) in rows:
                doc.add_paragraph(text)
        else:
            add_table(title, headers, rows)
    if "Минимальный охват" in sheets:
        headers, rows = sheets["Минимальный охват"]
        add_table("Минимальный охват", headers, [
            (*row[:4], f"{row[4]:.2%}".replace(".", ",") if row[4] is not None else "—") for row in rows
        ])
    if "Несопоставленные показатели" in sheets:
        headers, rows = sheets["Несопоставленные показатели"]
        add_table("Несопоставленные показатели", headers, [
            (title, count, total if total is not None else "—",
             f"{ratio:.2%}".replace(".", ",") if ratio is not None else "—", detail)
            for title, count, total, ratio, detail in rows
        ])
    tables = snapshot["table_metrics"]
    for title, metric in (
        ("Типы продуктов в сравнении банков", tables["benchmark"]["product_types"]),
        ("Механики новых продуктов", tables["ideas"]["mechanisms"]),
        ("Выгоды акций", tables["promotions"]["benefits"]),
        ("Каналы продвижения", tables["promotions"].get("channels")),
    ):
        if metric is None:
            continue
        rows = [
            (labels[row["id"]], row["count"], metric["denominator"],
             f'{row["share_pct"]:.2f}'.replace(".", ",") + " %" if row["share_pct"] is not None else "—")
            for row in metric["ranking"][:5]
        ]
        add_table(title, ("Категория", "Строк с категорией", "Всего строк", "Доля"), rows)
        doc.add_paragraph(f'Без категории по показателю осталось {_unresolved_count(metric)} строк.')
    if "Охват извлечения" in sheets:
        headers, rows = sheets["Охват извлечения"]
        add_table("Охват извлечения", headers[:7], [(row[0].partition(" · ")[0], *row[1:7]) for row in rows])
        add_table("Строки по итогам проверки", (headers[0], *headers[7:]),
                  [(row[0], *row[7:]) for row in rows])
    headers, rows = sheets["Охват показателей"]
    add_table("Охват показателей", headers[:5], [row[:5] for row in rows])
    detailed = [(row[0], *row[5:]) for row in rows if row[5] is not None]
    if detailed:
        add_table("Поля строк без категории", (headers[0], "Поле пустое", "Поле скрыто", "Текст доступен"), detailed)
    for title in ("Охват полей", "Проблемы одного банка",
                  "Механики новых продуктов", "Охват примеров", "Примеры категорий", "Примеры механик",
                  "Основания по механикам"):
        if title in sheets:
            add_table(title, *sheets[title])
    headers, rows = sheets["Рейтинги"]
    add_table("Полные рейтинги", headers, [
        (*row[:6], f"{row[6]:.2%}".replace(".", ",") if row[6] is not None else "—", row[7])
        for row in rows
    ])
    if "Сводка по темам" in sheets:
        headers, rows = sheets["Сводка по темам"]
        add_table("Предварительные темы в несопоставленных строках", headers, rows)

    doc.save(path)
