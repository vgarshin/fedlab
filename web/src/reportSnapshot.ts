const labels: Record<string, string> = {
  benchmark: "Сравнение банков", ideas: "Новые продукты", promotions: "Акции",
  by_bank: "По банкам", problems: "Проблемы", causes: "Причины", product_types: "Типы продуктов",
  causes_by_problem: "Причины по проблемам", causes_by_product: "Причины по типам продуктов",
  product_types_by_age: "Типы продуктов по возрасту", mechanisms: "Механики",
  triggers: "Условия участия", benefits: "Выгоды", channels: "Каналы продвижения", goals: "Цели акций",
  vtb: "ВТБ", sber: "Сбер", alfa: "Альфа-Банк", ozon: "Озон Банк", yandex: "Яндекс Банк",
  acquire: "Привлечение новых клиентов", retain: "Удержание существующих клиентов",
  increase_frequency: "Повышение частоты использования продукта",
};
const topicStatuses: Record<string, string> = {
  topics: "Есть предварительные темы", unclear: "Недостаточно данных для темы",
  missing_source: "Исходное значение отсутствует", not_assessed: "Тема не подтверждена",
};
const reviewReasons: Record<string, string> = {
  feature_only: "Описана функция продукта", downstream_effect: "Описано последствие",
  desired_result_only: "Описан желаемый результат", protected_source: "Исходное значение скрыто",
  balance_calculation_without_threshold: "Описан расчёт без порога",
  nonfinancial_threshold: "Описан нефинансовый барьер",
  activation_without_lock: "Описана активация без ограничения замены",
  random_category_is_separate: "Описан случайный выбор категории",
};
const fieldLabels: Record<string, string> = {
  bank: "Банк", product_type: "Тип продукта", problem: "Проблема", cause: "Причина",
  age: "Возраст", uniqueness: "Уникальность продукта", promotion: "Суть акции",
  channel: "Канал", goal: "Цель",
};

type Breakdown = { name: string; teams: number; students: number; works?: number; universities?: number };
type Example = { rowId: string; teamId: number; slide: number; text: string; productType?: string };
type Rank = {
  id: string; name: string; rank: number; count: number; share: number | null; definition: string;
  workCount?: number; mechanisms: string[]; exampleCount?: number; availableExamples?: number; examples: Example[];
};
type Metric = {
  path: string; title: string; denominator: number; unresolved: number; rows: Rank[];
  unmatchedSource?: { missing: number; protected: number; withText: number };
};
type RowCoverage = { key: string; name: string; rows: number; matched: number; unmatched: number };
type Diagnostic = {
  group: string;
  groupLabel: string;
  metric: string;
  metricLabel: string;
  rowId: string;
  teamId?: number;
  sourceSlide?: number;
  status: string;
  topics: { name: string; quote: string; slide: number }[];
};

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error();
  return value as Record<string, unknown>;
}

function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw new Error();
  return value;
}

function text(value: unknown): string {
  if (typeof value !== "string" || !value.trim()) throw new Error();
  return value;
}

function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) throw new Error();
  return value;
}

export function parseReportParticipation(value: unknown) {
  const participation = object(value);
  const coverage = object(participation.coverage);
  const students = count(coverage.distinct_linked_students);
  const studentsWithRegion = count(coverage.students_with_office_region);
  if (studentsWithRegion > students) throw new Error();
  function breakdown(key: string, name: string): Breakdown[] {
    return list(participation[key]).map(value => {
      const row = object(value);
      return {
        name: text(row[name]), teams: count(row.teams), students: count(row.students),
        works: key !== "university_labels" ? count(row.works) : undefined,
        universities: key !== "university_labels" ? count(row.universities) : undefined,
      };
    });
  }
  return {
    teams: count(participation.teams), works: count(participation.works),
    students, studentsWithRegion,
    universities: breakdown("university_labels", "label"), regions: breakdown("regions", "region"),
    districts: breakdown("federal_districts", "district"),
  };
}

export function parseReportSnapshot(value: unknown) {
  const snapshot = object(value);
  if (snapshot.schema_version !== 1) throw new Error();
  const source = object(snapshot.source);
  const categories = new Map(list(object(snapshot.taxonomy).categories).map(value => {
    const category = object(value);
    return [text(category.id), { name: text(category.name), definition: category.definition === undefined ? "" : text(category.definition) }] as const;
  }));
  const title = (key: string) => categories.get(key)?.name ?? (Object.hasOwn(labels, key) ? labels[key] : key);

  const unresolvedCount = (metric: Record<string, unknown>) => snapshot.status === "results"
    ? count(metric.unresolved_count) : list(metric.unresolved_row_ids).length;
  const metrics: Metric[] = [];
  function readMetrics(node: Record<string, unknown>, path: string[]) {
    if (path.length > 5) return;
    if (Object.hasOwn(node, "ranking")) {
      const denominator = count(node.denominator);
      const unresolved = unresolvedCount(node);
      if (unresolved > denominator) throw new Error();
      const rows = list(node.ranking).map(value => {
        const item = object(value);
        const share = item.share_pct;
        if (share !== null && (typeof share !== "number" || !Number.isFinite(share) || share < 0 || share > 100))
          throw new Error();
        const id = text(item.id);
        return {
          id, name: title(id), rank: count(item.rank), count: count(item.count), share,
          definition: categories.get(id)?.definition ?? "",
          workCount: item.work_count === undefined ? undefined : count(item.work_count),
          mechanisms: item.mechanisms === undefined ? [] : list(item.mechanisms).map(text),
          exampleCount: item.example_count === undefined ? undefined : count(item.example_count),
          availableExamples: item.available_examples === undefined ? undefined : count(item.available_examples),
          examples: item.example_count === undefined || item.examples === undefined ? [] : list(item.examples).map(value => {
            const example = object(value);
            return {
              rowId: text(example.row_id), teamId: count(example.team_id), slide: count(example.slide),
              text: text(example.text), productType: example.product_type === undefined ? undefined : text(example.product_type),
            };
          }),
        };
      });
      const source = node.unmatched_source === undefined ? undefined : object(node.unmatched_source);
      const unmatchedSource = source && {
        missing: count(source.missing), protected: count(source.protected), withText: count(source.with_text),
      };
      if (unmatchedSource && unmatchedSource.missing + unmatchedSource.protected + unmatchedSource.withText !== unresolved)
        throw new Error();
      metrics.push({ path: path.join("/"), title: path.map(title).join(" / "), denominator, unresolved, rows, unmatchedSource });
      return;
    }
    for (const [key, item] of Object.entries(node)) {
      if (item && typeof item === "object" && !Array.isArray(item)) readMetrics(object(item), [...path, key]);
    }
  }

  const sections = object(snapshot.table_metrics);
  for (const section of ["benchmark", "ideas", "promotions"]) readMetrics(object(sections[section]), [section]);
  if (!metrics.length) throw new Error();
  function readRowCoverage(key: string, value: unknown): RowCoverage {
    const item = object(value);
    const rows = count(item.rows);
    const matched = count(item.matched);
    const unmatched = count(item.unmatched);
    if (matched + unmatched !== rows) throw new Error();
    return { key, name: key === "overall" ? "Все таблицы" : title(key), rows, matched, unmatched };
  }
  const rowMatches = snapshot.row_match_coverage === undefined ? undefined : object(snapshot.row_match_coverage);
  const rawWorkMatches = rowMatches?.works === undefined ? undefined : object(rowMatches.works);
  const workMatches = rawWorkMatches && {
    total: count(rawWorkMatches.total),
    matched: count(rawWorkMatches.matched),
    unmatched: count(rawWorkMatches.unmatched),
  };
  if (workMatches && workMatches.matched + workMatches.unmatched !== workMatches.total) throw new Error();
  const rowMatchCoverage = rowMatches && {
    overall: readRowCoverage("overall", rowMatches.overall),
    tables: Object.entries(object(rowMatches.tables)).map(([key, value]) => readRowCoverage(key, value)),
    byBank: Object.entries(object(rowMatches.by_bank)).map(([key, value]) => readRowCoverage(key, value)),
    works: workMatches,
  };
  const unresolvedCoverage = snapshot.unresolved_coverage === undefined ? undefined : (() => {
    const coverage = object(snapshot.unresolved_coverage);
    const indicator = (key: string) => {
      const item = object(coverage[key]);
      return { value: count(item.count), total: item.total === null ? null : count(item.total) };
    };
    return {
      works: indicator("works"),
      rows: indicator("rows"),
      pairs: indicator("pairs"),
      pairsWithTopics: indicator("pairs_with_topics"),
      rowsWithTopics: indicator("rows_with_topics"),
      missingSourceRows: count(coverage.missing_source_rows),
    };
  })();
  const evidence = snapshot.evidence_coverage === undefined ? undefined : object(snapshot.evidence_coverage);
  const evidenceCoverage = evidence && {
    deferred: count(evidence.deferred_recovery_candidates),
    tables: Object.entries(object(evidence.tables)).map(([key, value]) => {
      const table = object(value);
      const statuses = object(table.works_by_status);
      const total = count(table.works_total);
      const withRows = count(statuses.complete) + count(statuses.partial);
      return {
        key, name: title(key), rows: count(table.rows), excluded: count(table.excluded),
        restored: table.restored === undefined ? 0 : count(table.restored),
        total, withRows, withoutRows: total - withRows,
        otherWithoutRows: count(statuses.not_reviewed) + count(statuses.missing),
        unreadable: count(statuses.unreadable), invalid: count(statuses.invalid),
        fields: Object.entries(object(table.fields)).map(([field, value]) => {
          const counts = object(value);
          return { field, name: fieldLabels[field] ?? field, missing: count(counts.missing), protected: count(counts.protected) };
        }),
      };
    }),
  };

  const byBank = object(sections.benchmark).by_bank;
  const bankExclusivity = byBank === undefined ? [] : Object.entries(object(byBank)).map(([bank, value]) => {
    const data = object(value);
    const problems = object(data.problems);
    const categories = data.exclusive_problem_ids === undefined ? [] : list(data.exclusive_problem_ids);
    return {
      bank: title(bank), rows: count(problems.denominator),
      unresolved: unresolvedCount(problems),
      categories: categories.map(id => title(text(id))).sort((a, b) => a.localeCompare(b, "ru")),
    };
  });

  const evidenceLinks = new Map((snapshot.evidence_links === undefined ? [] : list(snapshot.evidence_links)).map(value => {
    const link = object(value);
    return [text(link.row_id), { teamId: count(link.team_id), sourceSlide: count(link.slide) }] as const;
  }));
  const diagnostics: Diagnostic[] = snapshot.unresolved_topics === undefined ? [] :
    list(object(snapshot.unresolved_topics).cases).map(value => {
      const row = object(value);
      const status = text(row.status);
      if (!Object.hasOwn(topicStatuses, status)) throw new Error();
      const rowId = text(row.row_id);
      const group = text(row.group);
      const metric = text(row.metric);
      return {
        rowId, group, groupLabel: title(group), metric, metricLabel: title(metric), ...evidenceLinks.get(rowId),
        status: typeof row.review_reason === "string" && Object.hasOwn(reviewReasons, row.review_reason)
          ? reviewReasons[row.review_reason] : topicStatuses[status],
        topics: list(row.topics).map(value => {
          const topic = object(value);
          return { name: text(topic.topic), quote: text(topic.quote), slide: count(topic.slide) };
        }),
      };
    });

  return {
    snapshotId: text(snapshot.snapshot_id), draft: snapshot.status === "draft", runId: count(source.run_id),
    pilotWorks: Array.isArray(source.pilot_team_ids) ? source.pilot_team_ids.length : 0,
    semantic: source.classification_mode === "semantic",
    exactAliasesOnly: source.classification_mode === "exact_aliases",
    noUniversityRoster: !source.roster_version &&
      (source.participation_basis === "worksheet_only" || source.participation_basis === "inventory_only"),
    rosterWithoutWorksheet: Boolean(source.roster_version) && source.participation_basis === "inventory_only",
    hasWorksheet: ["worksheet_only", "worksheet_universities", "worksheet_roster"].includes(String(source.participation_basis)),
    noOfficeGlossary: ["worksheet_universities", "worksheet_roster"].includes(String(source.participation_basis)) && !source.glossary_version,
    rosterVersion: typeof source.roster_version === "string" ? source.roster_version : undefined,
    glossaryVersion: typeof source.glossary_version === "string" ? source.glossary_version : undefined,
    ...parseReportParticipation(snapshot.participation),
    metrics, diagnostics, bankExclusivity, evidenceCoverage, rowMatchCoverage, unresolvedCoverage,
  };
}

export type ReportSnapshot = ReturnType<typeof parseReportSnapshot>;
