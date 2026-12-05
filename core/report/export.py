"""Render the same Report snapshot as Russian-language XLSX and DOCX files."""

from collections import Counter
from itertools import chain
from pathlib import Path
from typing import BinaryIO

from docx import Document
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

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

_METHOD = [
    "Несопоставленные строки — строки исходной таблицы без однозначного значения для конкретного показателя. "
    "Значение могло отсутствовать, не подойти ни к одной категории или оказаться неоднозначным. "
    "Одна строка может иметь категорию для одного показателя и остаться несопоставленной для другого.",
    "Доля категории = число строк с категорией ÷ все строки в соответствующей группе × 100%. "
    "Несопоставленные строки входят в знаменатель. Группа может охватывать всю таблицу, отдельный банк, "
    "возрастной сегмент или другую подгруппу, указанную в показателе.",
    "Если у строки несколько категорий, в каждой она считается один раз. Поэтому сумма долей "
    "может превышать 100%. При нулевом знаменателе доля не рассчитывается.",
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


def _rankings(node, path=()):
    if "ranking" in node and "denominator" in node:
        yield path, node
        return
    for key, value in node.items():
        if isinstance(value, dict):
            yield from _rankings(value, (*path, key))


def _report_data(snapshot: dict) -> tuple[dict, dict]:
    source, participation, classified = (snapshot[key] for key in ("source", "participation", "classification"))
    labels = {**_LABELS, **{category["id"]: category["name"] for category in snapshot["taxonomy"]["categories"]}}
    overview = [
        ("Статус", "Внутренний черновик"), ("Идентификатор снимка", snapshot["snapshot_id"]),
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
        unresolved = len(metric["unresolved_row_ids"])
        coverage.append((title, metric["denominator"], unresolved))
        for row in metric["ranking"]:
            share = row["share_pct"]
            rankings.append((title, row["rank"], labels[row["id"]], row["count"], metric["denominator"],
                             share / 100 if share is not None else None, unresolved))
    example = snapshot["table_metrics"]["benchmark"]["product_types"]
    method = list(_METHOD)
    if example["ranking"]:
        first = example["ranking"][0]
        share = f'{first["share_pct"]:.2f}'.replace(".", ",")
        method.append(f'Пример из пилота. «{labels[first["id"]]}» отмечена в {first["count"]} из '
                      f'{example["denominator"]} строк сравнения банков. Доля составляет {share} %. '
                      f'Тип продукта не определён для {len(example["unresolved_row_ids"])} строк.')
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
        "Рейтинги": (("Показатель", "Место", "Категория", "Строк с категорией", "Всего строк в группе",
                      "Доля строк в группе", "Несопоставленные строки"), rankings),
        "Охват показателей": (("Показатель", "Всего строк в группе", "Несопоставленные строки"), coverage),
    }
    exclusive = []
    for bank, data in snapshot["table_metrics"]["benchmark"].get("by_bank", {}).items():
        ids = data.get("exclusive_problem_ids", [])
        names = sorted(labels[category] for category in ids)
        problems = data["problems"]
        exclusive.append((labels[bank], problems["denominator"], len(problems["unresolved_row_ids"]),
                          ", ".join(names) or "—"))
    if exclusive:
        sheets["Проблемы одного банка"] = (
            ("Банк", "Всего строк", "Несопоставленные строки", "Категории, отмеченные только у этого банка"),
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
                metric, case["row_id"], _TOPIC_STATUSES[case["status"]],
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
                sheet.cell(sheet.max_row, 6).number_format = "0.00%"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="174A76")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[1].height = 30
        sheet.freeze_panes = "A2"
        if title != "Методика":
            sheet.auto_filter.ref = sheet.dimensions
        for index, column in enumerate(sheet.columns, start=1):
            content_width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[get_column_letter(index)].width = min(72, content_width + 5)
        if title == "Методика":
            for row in sheet.iter_rows(min_row=2, max_col=1):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
                sheet.row_dimensions[row[0].row].height = 55
        if title == "Неструктурированные темы":
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
    book.save(path)


def export_docx(snapshot: dict, path: Path | BinaryIO) -> None:
    sheets, labels = _report_data(snapshot)
    doc = Document()
    doc.add_heading("Аналитический отчёт" if snapshot["source"].get("classification_mode") in {"exact_aliases", "semantic"}
                    else "Пилотный аналитический отчёт", 0)
    doc.add_paragraph("Внутренний черновик · Федеральная лаборатория бизнес-решений")

    def add_table(title, headers, rows):
        doc.add_heading(title, 1)
        table = doc.add_table(rows=1, cols=len(headers))
        table.style = "Light Shading Accent 1"
        for cell, value in zip(table.rows[0].cells, headers, strict=True):
            cell.text = value
        for row in rows:
            for cell, value in zip(table.add_row().cells, row, strict=True):
                cell.text = str(value)

    for title in ("Сводка", "Методика", "Вузы", "Регионы офисов", "Федеральные округа"):
        headers, rows = sheets[title]
        if title == "Методика":
            doc.add_heading(title, 1)
            for (text,) in rows:
                doc.add_paragraph(text)
        else:
            add_table(title, headers, rows)
    tables = snapshot["table_metrics"]
    for title, metric in (
        ("Типы продуктов в сравнении банков", tables["benchmark"]["product_types"]),
        ("Механики новых продуктов", tables["ideas"]["mechanisms"]),
        ("Выгоды акций", tables["promotions"]["benefits"]),
    ):
        rows = [
            (labels[row["id"]], row["count"], metric["denominator"],
             f'{row["share_pct"]:.2f}'.replace(".", ",") + " %" if row["share_pct"] is not None else "—")
            for row in metric["ranking"][:5]
        ]
        add_table(title, ("Категория", "Строк с категорией", "Всего строк", "Доля"), rows)
        doc.add_paragraph(f'Несопоставленные строки по показателю: {len(metric["unresolved_row_ids"])}.')
    for title in ("Охват показателей", "Проблемы одного банка"):
        if title in sheets:
            add_table(title, *sheets[title])
    headers, rows = sheets["Рейтинги"]
    add_table("Полные рейтинги", headers, [
        (*row[:5], f"{row[5]:.2%}".replace(".", ",") if row[5] is not None else "—", row[6])
        for row in rows
    ])
    if "Сводка по темам" in sheets:
        headers, rows = sheets["Сводка по темам"]
        add_table("Предварительные темы в несопоставленных строках", headers, rows)

    sizes = {"Title": 16, "Heading 1": 14}
    cell_paragraphs = (paragraph for table in doc.tables for row in table.rows
                       for cell in row.cells for paragraph in cell.paragraphs)
    for paragraph in chain(doc.paragraphs, cell_paragraphs):
        size = sizes.get(paragraph.style.name, 10)
        for run in paragraph.runs:
            run.font.name = "Arial"
            run.font.size = Pt(size)
    doc.save(path)
