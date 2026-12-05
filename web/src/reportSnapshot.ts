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

type Breakdown = { name: string; teams: number; students: number; works?: number; universities?: number };
type Rank = { id: string; name: string; rank: number; count: number; share: number | null };
type Metric = { path: string; title: string; denominator: number; unresolved: number; rows: Rank[] };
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
    return [text(category.id), text(category.name)];
  }));
  const title = (key: string) => categories.get(key) ?? (Object.hasOwn(labels, key) ? labels[key] : key);

  const metrics: Metric[] = [];
  function readMetrics(node: Record<string, unknown>, path: string[]) {
    if (path.length > 5) return;
    if (Object.hasOwn(node, "ranking")) {
      const denominator = count(node.denominator);
      const unresolved = list(node.unresolved_row_ids).length;
      if (unresolved > denominator) throw new Error();
      const rows = list(node.ranking).map(value => {
        const item = object(value);
        const share = item.share_pct;
        if (share !== null && (typeof share !== "number" || !Number.isFinite(share) || share < 0 || share > 100))
          throw new Error();
        const id = text(item.id);
        return { id, name: title(id), rank: count(item.rank), count: count(item.count), share };
      });
      metrics.push({ path: path.join("/"), title: path.map(title).join(" / "), denominator, unresolved, rows });
      return;
    }
    for (const [key, item] of Object.entries(node)) {
      if (item && typeof item === "object" && !Array.isArray(item)) readMetrics(object(item), [...path, key]);
    }
  }

  const sections = object(snapshot.table_metrics);
  for (const section of ["benchmark", "ideas", "promotions"]) readMetrics(object(sections[section]), [section]);
  if (!metrics.length) throw new Error();

  const byBank = object(sections.benchmark).by_bank;
  const bankExclusivity = byBank === undefined ? [] : Object.entries(object(byBank)).map(([bank, value]) => {
    const data = object(value);
    const problems = object(data.problems);
    const categories = data.exclusive_problem_ids === undefined ? [] : list(data.exclusive_problem_ids);
    return {
      bank: title(bank), rows: count(problems.denominator),
      unresolved: list(problems.unresolved_row_ids).length,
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
        status: topicStatuses[status],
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
    metrics, diagnostics, bankExclusivity,
  };
}

export type ReportSnapshot = ReturnType<typeof parseReportSnapshot>;
