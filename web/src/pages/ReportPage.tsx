import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import { api, ApiError } from "../api";
import { parseReportParticipation, parseReportSnapshot, type ReportSnapshot } from "../reportSnapshot";

function StageProgress({ label, done, total }: { label: string; done?: number; total?: number }) {
  return <progress className="report-stage-progress" aria-label={label}
    max={total && total > 0 ? total : 1}
    value={total === 0 ? 1 : total == null ? undefined : done ?? 0} />;
}

const pipelineStages: Record<PipelineStep, string> = {
  prepare: "Подготовка исходных данных", scan: "Извлечение таблиц", recover: "Разбор сложных таблиц",
  taxonomy: "Формирование категорий", semantic: "Классификация и формирование отчёта", complete: "Отчёт сохранён",
};
const pipelineSteps = ["prepare", "scan", "recover", "taxonomy", "semantic"] as const;

function stageHeading(step: typeof pipelineSteps[number], label = pipelineStages[step]) {
  return `${pipelineSteps.indexOf(step) + 1}. ${label}`;
}

const pipelineErrors: Record<string, string> = {
  pipeline_changed: "Набор данных или задача изменились. Проверьте текущий запуск.",
  pipeline_busy: "Дождитесь завершения текущего подбора категорий или классификации.",
  recovery_pending: "Дождитесь завершения уже запущенного восстановления.",
  pipeline_timeout: "Истекло время ожидания. Проверьте состояние этапа ниже.",
  prepare_failed: "Не удалось подготовить исходные данные.",
  worksheet_missing: "Для анализа нужна ведомость Moodle.",
  scan_failed: "Нет успешно обработанных работ.",
  interrupted: "Извлечение было прервано. Продолжение использует уже проверенные работы.",
  settings_missing: "Проверьте модель и опубликованные промпты аналитики.",
  no_categories: "Не удалось получить категории для классификации.",
  invalid_response: "Ответ модели не прошёл проверку. Проверьте этап ниже.",
  "Increase the pipeline budget": "Увеличьте общий лимит, чтобы продолжить.",
  budget_limit: "На текущем этапе достигнут лимит. Проверьте состояние этапа ниже.",
};

type PipelineStep = "prepare" | "scan" | "recover" | "taxonomy" | "semantic" | "complete";

type PipelineProgress = {
  status: "running" | "complete" | "failed";
  step: PipelineStep;
  cap_rub: number;
  done: number | null;
  total: number | null;
  skipped: number | null;
  error: string | null;
};

function WholePipeline({ runId }: { runId: number }) {
  const client = useQueryClient();
  const url = `/api/reports/runs/${runId}/pipeline`;
  const queryKey = ["report-pipeline", runId];
  const [cap, setCap] = useState<string>();
  const current = useQuery({
    queryKey,
    queryFn: () => api.get<PipelineProgress | null>(url),
    refetchInterval: query => query.state.data?.status === "running" ? 1500 : false,
  });
  const progress = current.data;
  const limit = cap ?? String(progress?.status === "failed" ? progress.cap_rub : 1000);
  const run = useMutation({
    mutationFn: (resume: boolean) => resume ? api.post<PipelineProgress>(url + "/resume", { cap_rub: Number(limit) }) :
      api.post<PipelineProgress>(url, { cap_rub: Number(limit) }),
    onSuccess: job => client.setQueryData(queryKey, job),
  });
  const currentStep = progress?.step;
  const currentStatus = progress?.status;
  useEffect(() => {
    if (currentStep) void client.invalidateQueries({ predicate: query =>
      String(query.queryKey[0]).startsWith("report-") && query.queryKey[0] !== "report-pipeline" && query.queryKey[1] === runId });
    if (currentStatus === "complete") void client.invalidateQueries({ queryKey: ["report-snapshots"] });
  }, [client, runId, currentStep, currentStatus]);
  const stage = progress?.step === "complete" ? pipelineSteps.length :
    progress ? pipelineSteps.findIndex(step => step === progress.step) : 0;
  const error = run.error?.message ?? progress?.error ?? current.error?.message;
  const running = progress?.status === "running";
  return <section className="card" id="report-whole-pipeline">
    <h2>Полный цикл анализа</h2>
    <p className="muted small">Использует подготовленную выборку или весь выбранный запуск. Автоматически выбирает сложные таблицы в пределах бюджета и утверждает категории, прошедшие проверку формата. Обработка продолжается на сервере после закрытия вкладки.</p>
    <ol className="report-pipeline-steps" aria-label="Этапы полного цикла">
      {pipelineSteps.map((step, index) => <li key={step}
        aria-current={progress?.step === step ? "step" : undefined}
        className={progress && index < stage ? "done" :
          progress?.step === step && progress.status === "failed" ? "failed" : undefined}>
        {pipelineStages[step]}{progress && index < stage && <span className="sr-only"> · Завершено</span>}
      </li>)}
    </ol>
    <div className="row">
      <label>Общий лимит, ₽ <input type="number" min="1" max="1500" step="1" value={running ? progress.cap_rub : limit}
        disabled={running || run.isPending} onChange={event => setCap(event.currentTarget.value)} /></label>
      <button className="btn primary" disabled={running || run.isPending || current.isLoading || !(Number(limit) >= 1 && Number(limit) <= 1500)}
        onClick={() => run.mutate(false)}>Запустить полный цикл</button>
      {progress?.status === "failed" && <button className="btn" disabled={run.isPending}
        onClick={() => run.mutate(true)}>Продолжить полный цикл</button>}
    </div>
    {progress && <>
      <StageProgress label="Полный цикл анализа" done={stage} total={pipelineSteps.length} />
      <p role="status">{pipelineStages[progress.step]}{progress.total != null && ` · ${progress.done ?? 0} из ${progress.total}`}</p>
      {running && <StageProgress label={pipelineStages[progress.step]} done={(progress.done ?? 0) +
        (progress.step === "recover" ? progress.skipped ?? 0 : 0)} total={progress.total ?? undefined} />}
      {progress.skipped != null && <p className="muted small">Автоматическое восстановление · Пропущено кандидатов: {progress.skipped}.</p>}
    </>}
    {error && <p className="error" role="alert">{pipelineErrors[error] ?? "Полный цикл остановлен. Проверьте состояние текущего этапа ниже."}</p>}
  </section>;
}

const number = new Intl.NumberFormat("ru-RU");
const percent = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2, style: "percent" });
const tableSections = [
  { id: "benchmark", title: "Таблица 1. Сравнение банков" },
  { id: "ideas", title: "Таблица 2. Новые продукты" },
  { id: "promotions", title: "Таблица 3. Акции" },
];

function ReportBars({ title, rows, max, detail }: {
  title: string; rows: { id: string; name: string; count: number; share?: number | null }[];
  max: number; detail?: string;
}) {
  return <div className="card report-chart">
    <h3>{title}</h3>
    {detail && <p className="muted small">{detail}</p>}
    {rows.length ? <ul className="report-bars">{rows.map(row => <li key={row.id}>
      <div className="report-bar-label"><span>{row.name}</span>
        <strong>{number.format(row.count)}{row.share != null ? ` · ${percent.format(row.share / 100)}` : ""}</strong>
      </div>
      <div className="report-bar-track" aria-hidden="true">
        <div className="report-bar-fill" style={{ width: max ? `${Math.min(100, 100 * row.count / max)}%` : "0%" }} />
      </div>
    </li>)}</ul> : <p className="muted small">Нет данных для диаграммы.</p>}
  </div>;
}

type Participation = ReturnType<typeof parseReportParticipation>;

function RegionCoverage({ data }: { data: Participation }) {
  const mapped = data.studentsWithRegion;
  const unmapped = data.students - mapped;
  const groups = [
    { label: "Регион определён", count: mapped },
    { label: "Регион не определён", count: unmapped },
  ];
  return <div className="card report-chart">
    <h3>Охват региональной привязки</h3>
    <p className="muted small">Участников: {number.format(data.students)}</p>
    {data.students > 0 ? <ul className="report-coverage-bars">
      {groups.map(({ label, count }, index) => {
        const share = count / data.students;
        return <li key={label}>
          <div className="report-coverage-track" aria-hidden="true">
            <div className={`report-coverage-fill${index ? " unknown" : ""}`} style={{ height: `${share * 100}%` }} />
          </div>
          <span>{label}</span>
          <strong>{number.format(count)} · {percent.format(share)}</strong>
        </li>;
      })}
    </ul> : <p className="muted small">Нет участников для диаграммы.</p>}
  </div>;
}

function ParticipationCharts({ data }: { data: Participation }) {
  const groups = [
    { title: "Топ‑5 вузов по числу участников", rows: data.universities },
    { title: "Топ‑5 регионов РОО/БГ по числу участников", rows: data.regions },
    { title: "Топ‑5 федеральных округов по числу участников", rows: data.districts },
  ];
  return <div className="report-chart-grid">
    <RegionCoverage data={data} />
    {groups.map(({ title, rows }) => {
      const ranked = [...rows].sort((a, b) => b.students - a.students || a.name.localeCompare(b.name, "ru")).slice(0, 5);
      return <ReportBars key={title} title={title} max={ranked[0]?.students ?? 0}
        rows={ranked.map(row => ({ id: row.name, name: row.name, count: row.students }))} />;
    })}
  </div>;
}

function ParticipationTable({ title, name, rows, geography = false }: {
  title: string; name: string; rows: ReportSnapshot["universities"]; geography?: boolean;
}) {
  return <details className="card" open>
    <summary>{title} ({number.format(rows.length)})</summary>
    <div className="tscroll"><table>
      <thead><tr><th scope="col">{name}</th><th scope="col">Команды</th>
        {geography && <><th scope="col">Работы</th><th scope="col">Вузы</th></>}
        <th scope="col">Участники</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.name}><th scope="row">{row.name}</th><td>{row.teams}</td>
        {geography && <><td>{row.works}</td><td>{row.universities}</td></>}<td>{row.students}</td></tr>)}
      {!rows.length && <tr><td colSpan={geography ? 5 : 3} className="muted">Нет сопоставленных данных.</td></tr>}
      </tbody>
    </table></div>
  </details>;
}

export type SavedSnapshot = { id: string; name: string; source_run_id: number };

type SourcePreparation = {
  pilot_team_ids?: number[] | null;
  execution_id: string;
  status: "queued" | "preparing" | "ready" | "failed";
  phase: "queued" | "inventory" | "worksheet" | "complete";
  error: string | null;
  works: number | null;
  eligibility: { eligible: number; unreadable: number } | null;
  eligible_with_hash: number | null;
  worksheet_available: boolean | null;
};

type TableScan = {
  status: "queued" | "scanning" | "complete" | "failed";
  error: string | null;
  total: number;
  processed: number;
  successful: number;
  failures: Record<string, number>;
  candidate_rows: number;
  candidate_slides: number;
};

const scanFailures: Record<string, string> = {
  source_missing: "Исходный PDF не найден",
  source_changed: "Хеш PDF изменился. Повторите подготовку исходных данных",
  read_failed: "Не удалось прочитать PDF",
  invalid_pdf: "PDF не удалось открыть или разобрать",
  scan_timeout: "Превышено время обработки PDF",
  scan_process_failed: "Обработка PDF завершилась с ошибкой",
};

type RecoveryOption = { team_id: number; team_name: string; slide: number; table: number };
type RecoveryResult = Omit<RecoveryOption, "team_name"> & {
  id: string;
  input_hash: string;
  status: "queued" | "running" | "complete" | "failed";
  error: string | null;
  model_id: string;
  prompt_version: number | null;
  accepted_rows: number;
  rows: { fields: Record<string, { text: string; slide: number } | null> }[];
  rejected_rows: number | null;
  cost_rub: number | null;
};

const recoveryKey = ({ team_id, slide, table }: Omit<RecoveryOption, "team_name">) => `${team_id}:${slide}:${table}`;
const recoveryErrors: Record<string, string> = {
  "Report model is unavailable": "Выберите доступную модель аналитики в Settings → Models → Analytics.",
  "Report prompt is unavailable": "Опубликуйте промпт восстановления таблиц на вкладке Prompts.",
  candidate_missing: "Слайд больше не доступен для восстановления.",
  source_changed: "Исходные данные изменились. Подготовьте данные заново.",
  input_changed: "Текст изменился после предпросмотра. Модель не вызывалась.",
  source_needs_redaction: "Текст нельзя отправить без дополнительного обезличивания.",
  input_too_large: "Текст превышает лимит одного запроса.",
  incomplete_response: "Ответ модели неполный.",
  invalid_response: "Ответ модели не прошёл проверку формата.",
  ungrounded_rows: "Модель не вернула ни одной строки с проверяемой цитатой.",
  interrupted: "Задача прервана. Статус оплаты уточняется по данным провайдера.",
  provider_error: "Не удалось получить ответ от Yandex.",
};

type RecoveryPreview = {
  input_hash: string;
  text: string;
  reservation_rub: number;
  model_id: string;
  prompt_version: number;
};
type RecoveryBatch = {
  id: string;
  cap_rub: number;
  accounted_rub: number;
  entries: (RecoveryResult & { reused: boolean })[];
};

const terminalRecovery = (status: string) => status === "complete" || status === "failed";

const recoveryStatus = {
  queued: "В очереди", running: "Обработка в Yandex", complete: "Проверка завершена", failed: "Задача не завершена",
};

const recoveredFieldNames: Record<string, string> = {
  bank: "Банк", product_type: "Тип продукта", problem: "Проблема", cause: "Причина",
  age: "Возраст", uniqueness: "Особенность", promotion: "Акция", channel: "Канал", goal: "Цель",
};

function RecoveredRows({ result }: { result: RecoveryResult }) {
  if (result.status !== "complete") return null;
  if (!result.rows?.length) return <p className="muted small">Проверенных строк не добавлено.</p>;
  return <details>
    <summary>Посмотреть проверенные строки ({result.rows.length})</summary>
    <ol>{result.rows.map((row, index) => <li key={index}>
      {Object.entries(row.fields).map(([field, value]) => value && <div key={field}>
        <strong>{recoveredFieldNames[field] ?? field}</strong> · {value.text}
      </div>)}
    </li>)}</ol>
  </details>;
}

function RecoveryPanel({ runId, executionId }: { runId: number; executionId: string }) {
  const client = useQueryClient();
  const base = `/api/reports/runs/${runId}`;
  const url = `${base}/recovery-batches`;
  const options = useQuery({
    queryKey: ["report-recovery-options", runId, executionId],
    queryFn: () => api.get<RecoveryOption[]>(`${base}/recoverable-slides`),
  });
  const resultKey = ["report-recoveries", runId, executionId];
  const pending = (entries: RecoveryResult[] | undefined) =>
    entries?.some(result => result.status === "queued" || result.status === "running");
  const results = useQuery({
    queryKey: resultKey,
    queryFn: () => api.get<RecoveryResult[]>(`${base}/recoveries`),
    refetchInterval: query => pending(query.state.data) ? 1000 : false,
  });
  const batchKey = ["report-recovery-batch", runId, executionId];
  const latest = useQuery({
    queryKey: batchKey,
    queryFn: () => api.get<RecoveryBatch | null>(url),
    refetchInterval: query => pending(query.state.data?.entries) ? 1000 : false,
  });

  const [picked, setPicked] = useState<string[]>([]);
  const [cap, setCap] = useState("25");
  const selected = (options.data ?? []).filter(option => picked.includes(recoveryKey(option)));
  const byScope = new Map<string, RecoveryResult>();
  for (const result of results.data ?? []) {
    const key = recoveryKey(result);
    if (!byScope.has(key)) byScope.set(key, result);
  }

  const preview = useMutation({
    mutationFn: async (items: RecoveryOption[]) => {
      const prepared = [];
      for (const option of items) {
        const { team_id, slide, table } = option;
        const value = await api.post<RecoveryPreview>(`${base}/recovery-preview`, { team_id, slide, table });
        prepared.push({ option, value });
      }
      return prepared;
    },
  });
  const start = useMutation({
    mutationFn: (batchId?: string) => batchId
      ? api.post<RecoveryBatch>(`${url}/${batchId}/resume`)
      : api.post<RecoveryBatch>(url, {
        cap_rub: Number(cap),
        selections: preview.data?.map(({ option, value }) => ({
          team_id: option.team_id, slide: option.slide, table: option.table, input_hash: value.input_hash,
        })),
      }),
    onSuccess: batch => {
      client.setQueryData(batchKey, batch);
      setPicked([]);
      preview.reset();
    },
    onSettled: async () => {
      await Promise.all([client.invalidateQueries({ queryKey: batchKey }), client.invalidateQueries({ queryKey: resultKey })]);
    },
  });

  const reservation = Number((preview.data?.reduce((total, item) => total + item.value.reservation_rub, 0) ?? 0).toFixed(6));
  const busy = preview.isPending || start.isPending;
  const errors: Record<string, string> = {
    ...recoveryErrors,
    "Report recovery preview changed": "Модель, промпт или данные изменились. Проверьте текст повторно.",
    "Recovery batch exceeds budget": "Выбранные запросы превышают лимит. Увеличьте лимит или сократите выборку.",
    "Report queue is unavailable": "Очередь недоступна. Сохранённый пакет можно отправить повторно.",
  };
  const error = start.error?.message ?? preview.error?.message;
  const batch = latest.data;
  const remaining = options.data && results.data
    ? options.data.filter(option => !byScope.has(recoveryKey(option))).length
    : undefined;
  const title = (option: Omit<RecoveryOption, "team_name">, name?: string) =>
    `${name ?? `Команда №${option.team_id}`} · Слайд ${option.slide} · Таблица ${option.table}`;

  return <section className="card" aria-labelledby="report-recovery-title">
    <h2 id="report-recovery-title">{stageHeading("recover")}</h2>
    <p className="muted small">Извлечение уже проверило все подходящие презентации в выбранном наборе. Восстановление дополняет его там, где найдена сложная или неполная таблица. Проверенные строки попадут в следующий черновик или отчёт.</p>
    <p>Для автоматического выбора нажмите <a href="#report-whole-pipeline">«Запустить полный цикл»</a>.
      Fedlab выберет кандидатов в пределах бюджета и покажет число пропущенных в блоке «Полный цикл анализа».</p>
    {batch && <div>
      <h3>Последний пакет восстановления</h3>
      <StageProgress label="Пакет восстановления" done={batch.entries.filter(entry => terminalRecovery(entry.status)).length} total={batch.entries.length} />
      <p role="status">Завершено {batch.entries.filter(entry => entry.status === "complete" || entry.status === "failed").length} из {batch.entries.length} ·
        Израсходовано или зарезервировано {number.format(batch.accounted_rub)} ₽ из {number.format(batch.cap_rub)} ₽</p>
      <p>Проверенных строк: {batch.entries.reduce((total, entry) => total + entry.accepted_rows, 0)} ·
        Отклонено строк: {batch.entries.reduce((total, entry) => total + (entry.rejected_rows ?? 0), 0)}</p>
    </div>}
    <details>
      <summary>Сложные случаи{remaining === undefined ? "" : ` · ожидают выбора: ${number.format(remaining)}`}</summary>
      <p className="muted small">Выберите до 20 сочетаний слайда и таблицы. Проверьте обезличенный текст и подтвердите один пакет платных запросов в Yandex.</p>
      {(options.isError || results.isError || latest.isError) && <p className="error">Не удалось загрузить список слайдов или результаты.</p>}
      {options.isLoading && <p role="status">Загрузка кандидатов…</p>}
      {options.isSuccess && !options.data.length && <p className="muted">Сложные таблицы автоматически не обнаружены.</p>}
      {Boolean(options.data?.length) && <>
        <div className="tscroll"><table>
          <thead><tr><th>Выбор</th><th>Кандидат</th><th>Результат</th></tr></thead>
          <tbody>{options.data?.map(option => {
            const key = recoveryKey(option);
            const checked = picked.includes(key);
            const result = byScope.get(key);
            return <tr key={key}>
              <td><input type="checkbox" aria-label={title(option, option.team_name)} checked={checked}
                disabled={busy || results.isLoading || Boolean(result) || (!checked && picked.length >= 20)}
                onChange={() => {
                  setPicked(previous => checked ? previous.filter(id => id !== key) : [...previous, key]);
                  preview.reset();
                  start.reset();
                }} /></td>
              <td>{title(option, option.team_name)}</td>
              <td>{result ? recoveryStatus[result.status] : "Ожидает выбора"}
                {result?.status === "complete" && ` · Принято строк: ${result.accepted_rows}`}
                {result && <RecoveredRows result={result} />}
                {result?.error && <div className="small error">{recoveryErrors[result.error] ?? "Ошибка восстановления."}</div>}
              </td>
            </tr>;
          })}</tbody>
        </table></div>
        <button className="btn" disabled={busy || !selected.length} onClick={() => preview.mutate(selected)}>
          {preview.isPending ? "Подготовка текста…" : `Проверить текст · ${selected.length}`}
        </button>
      </>}
      {preview.isPending && <StageProgress label="Подготовка обезличенных фрагментов" />}
      {error && <p className="error" role="alert">{errors[error] ?? "Не удалось выполнить операцию восстановления."}</p>}
      {preview.data && <>
        {preview.data.map(({ option, value }) => <details key={recoveryKey(option)} open={preview.data.length === 1}>
          <summary>{title(option, option.team_name)} · {value.model_id} · Промпт версии {value.prompt_version}</summary>
          <pre>{value.text.replaceAll("␞", "────────")}</pre>
        </details>)}
        <p>Оценка резерва для пакета: {number.format(reservation)} ₽</p>
        <div className="row">
          <label>Лимит пакета, ₽ <input type="number" min="0.01" max="100" step="0.01" value={cap}
            disabled={busy} onChange={event => setCap(event.currentTarget.value)} /></label>
          <button className="btn primary" disabled={busy || !(Number(cap) > 0 && Number(cap) <= 100 && Number(cap) >= reservation)}
            onClick={() => start.mutate(undefined)}>Подтвердить пакет и отправить в Yandex</button>
        </div>
      </>}
      {batch && <>
        <h3>Слайды последнего пакета</h3>
        <ul>{batch.entries.map(entry => <li key={entry.id}>
          {title(entry, options.data?.find(option => recoveryKey(option) === recoveryKey(entry))?.team_name)}
          {" · "}{recoveryStatus[entry.status]} · Принято строк: {entry.accepted_rows}
          {entry.rejected_rows != null && ` · Отклонено: ${entry.rejected_rows}`}
          {entry.reused ? " · Использована существующая задача" :
            entry.cost_rub != null ? ` · ${number.format(entry.cost_rub)} ₽` : ""}
          <RecoveredRows result={entry} />
          {entry.error && <p className="error">{recoveryErrors[entry.error] ?? "Ошибка восстановления."}</p>}
        </li>)}</ul>
        {batch.entries.some(entry => entry.status === "queued") && <button className="btn"
          disabled={busy} onClick={() => start.mutate(batch.id)}>Повторить отправку пакета в очередь</button>}
      </>}
    </details>
  </section>;
}

const draftErrors: Record<string, string> = {
  "Wait for pending model recovery": "Дождитесь завершения восстановления сложных таблиц.",
  "Pinned worksheet changed": "Ведомость Moodle изменилась. Повторите подготовку исходных данных.",
  "Roster join key changed": "Ключ сопоставления изменился. Загрузите реестр участников заново в настройках.",
};

const semanticSteps: Record<string, string> = {
  report_taxonomy: "Подбор категорий",
  report_taxonomy_review: "Проверка категорий",
  report_classify: "Классификация по смыслу",
  report_unresolved_topics: "Темы несопоставленных строк",
};

type SemanticReadiness = {
  corpus: { works: number; rows: number; records: number };
  steps: { stage: string; model_id: string | null; prompt_version: number | null }[];
};

type TaxonomyCategory = { id: string; name: string; definition: string; aspect: string; example_ids: string[] };

type TaxonomyJob = {
  id: string;
  status: "queued" | "running" | "complete" | "failed" | "approved";
  sample_size: number;
  cap_rub: number;
  spent_rub: number;
  completed_steps: number;
  rejected_categories?: number;
  categories: TaxonomyCategory[];
  parent_id: string | null;
  reused_from?: { run_id: number; taxonomy_id: string } | null;
  diagnostic?: string | null;
  error: string | null;
};

const taxonomyStatus = {
  queued: "В очереди", running: "Обработка", complete: "Готово к проверке",
  failed: "Не завершено", approved: "Утверждено",
};

const taxonomyErrors: Record<string, string> = {
  ...draftErrors,
  "Taxonomy requires a pinned worksheet": "Для обезличивания нужна ведомость Moodle. Повторите подготовку данных.",
  "No usable taxonomy evidence": "Нет подходящих строк для подбора категорий.",
  "Report model is unavailable": "Проверьте модель аналитики в Settings → Models → Analytics.",
  "Report prompt is unavailable": "Опубликуйте промпт аналитики на вкладке Prompts.",
  budget_limit: "Лимита недостаточно для следующего запроса.",
  input_too_large: "Размер запроса превысил допустимый предел.",
  invalid_response: "Ответ модели не прошёл проверку.",
  provider_error: "Не удалось получить ответ от Yandex.",
};

const categoryAspects: Record<string, string> = {
  product_type: "Тип продукта", problem: "Проблема", cause: "Причина", mechanism: "Механизм",
  trigger: "Условие участия", benefit: "Выгода", channel: "Канал",
};

function CategoryEditor({ job, url, onSaved, onApprove, approving }: {
  job: TaxonomyJob; url: string; onSaved: (job: TaxonomyJob) => void; onApprove: () => void; approving: boolean;
}) {
  const [categories, setCategories] = useState<TaxonomyCategory[]>();
  const save = useMutation({
    mutationFn: (items: TaxonomyCategory[]) => api.post<TaxonomyJob>(`${url}/${job.id}/revision`, { categories: items }),
    onSuccess: result => { setCategories(undefined); onSaved(result); },
  });
  const modify = (id: string, patch: Partial<TaxonomyCategory>) =>
    setCategories(items => items?.map(item => item.id === id ? { ...item, ...patch } : item));
  const add = () => {
    if (!categories) return;
    let suffix = 1;
    while (categories.some(category => category.id === `custom_${suffix}`)) suffix++;
    setCategories([...categories, { id: `custom_${suffix}`, aspect: "product_type", name: "", definition: "", example_ids: [] }]);
  };
  if (!categories) return <>
    <ul>{job.categories.map(category => <li key={category.id}>
      <strong>{category.name}</strong> · {categoryAspects[category.aspect]} · {category.definition}
    </li>)}</ul>
    <div className="row">
      <button className="btn" disabled={approving} onClick={() => setCategories(job.categories)}>Редактировать категории</button>
      {job.status === "complete" && job.categories.length > 0 &&
        <button className="btn primary" disabled={approving} onClick={onApprove}>Утвердить категории</button>}
    </div>
  </>;
  return <div>
    <p className="muted small">Изменения сохраняются в новой версии. При объединении остаются название и определение выбранной категории.</p>
    {categories.map((category, index) => <fieldset className="report-category-editor" key={category.id} disabled={save.isPending}>
      <legend>{category.name || `Новая категория ${index + 1}`}</legend>
      <div className="report-category-fields">
        <div className="report-category-options">
          <label>Название <input maxLength={160} value={category.name}
            onChange={event => modify(category.id, { name: event.currentTarget.value })} /></label>
          <label>Показатель <select value={category.aspect}
            onChange={event => modify(category.id, { aspect: event.currentTarget.value, example_ids: [] })}>
            {Object.entries(categoryAspects).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></label>
          <label>Объединить с <select value="" onChange={event => {
            const target = event.currentTarget.value;
            if (!target) return;
            setCategories(categories.filter(item => item.id !== category.id).map(item => item.id === target
              ? { ...item, example_ids: [...new Set([...item.example_ids, ...category.example_ids])] } : item));
          }}>
            <option value="">Выберите категорию</option>
            {categories.filter(item => item.id !== category.id && item.aspect === category.aspect && item.name.trim())
              .map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
        </div>
        <label className="report-category-definition">Определение <textarea maxLength={600} value={category.definition}
          onChange={event => modify(category.id, { definition: event.currentTarget.value })} /></label>
      </div>
      <button className="btn" onClick={() => setCategories(categories.filter(item => item.id !== category.id))}>Удалить</button>
    </fieldset>)}
    <div className="row">
      <button className="btn" disabled={save.isPending || categories.length >= 100} onClick={add}>Добавить категорию</button>
      <button className="btn primary" disabled={save.isPending || !categories.length ||
        categories.some(item => !item.name.trim() || !item.definition.trim())}
        onClick={() => save.mutate(categories)}>Сохранить новую версию</button>
      <button className="btn" disabled={save.isPending} onClick={() => { save.reset(); setCategories(undefined); }}>Отменить правки</button>
    </div>
    {save.error && <p className="error" role="alert">Не удалось сохранить категории. Проверьте названия, определения и повторы.</p>}
  </div>;
}

function TaxonomyPanel({ runId }: { runId: number }) {
  const client = useQueryClient();
  const key = ["report-taxonomy", runId];
  const url = `/api/reports/runs/${runId}/taxonomy`;
  const [cap, setCap] = useState("20");
  const latest = useQuery({
    queryKey: key,
    queryFn: () => api.get<TaxonomyJob | null>(url),
    refetchInterval: query => ["queued", "running"].includes(query.state.data?.status ?? "") ? 1500 : false,
  });
  const start = useMutation({
    mutationFn: () => api.post<TaxonomyJob>(url, { cap_rub: Number(cap) }),
    onSuccess: job => { setSelectedVersion(""); client.setQueryData(key, job); },
  });
  const retry = useMutation({
    mutationFn: (id: string) => api.post<TaxonomyJob>(`${url}/${id}/retry`),
    onSuccess: job => { setSelectedVersion(""); client.setQueryData(key, job); },
  });
  const approve = useMutation({
    mutationFn: (id: string) => api.put<TaxonomyJob>(`${url}/${id}/approve`, {}),
    onSuccess: job => { setSelectedVersion(""); client.setQueryData(key, job); },
  });
  const available = useQuery({
    queryKey: ["report-taxonomy-reusable", runId],
    queryFn: () => api.get<{ id: string; run_id: number; run_name: string }[]>(`${url}/reusable`),
  });
  const [reuseId, setReuseId] = useState("");
  const reuse = useMutation({
    mutationFn: () => api.post<TaxonomyJob>(`${url}/reuse`, { source_id: reuseId }),
    onSuccess: job => { setSelectedVersion(""); setReuseId(""); client.setQueryData(key, job); },
  });
  const versionKey = ["report-taxonomy-versions", runId];
  const versions = useQuery({ queryKey: versionKey, queryFn: () => api.get<TaxonomyJob[]>(`${url}/versions`) });
  const [selectedVersion, setSelectedVersion] = useState("");
  const latestId = latest.data?.id;
  const latestStatus = latest.data?.status;
  useEffect(() => {
    if (latestId) void client.invalidateQueries({ queryKey: ["report-taxonomy-versions", runId] });
  }, [client, latestId, latestStatus, runId]);
  const job = versions.data?.find(version => version.id === selectedVersion && version.id !== latestId) ?? latest.data;
  const error = start.error ?? retry.error ?? approve.error ?? latest.error ?? versions.error ?? reuse.error ?? available.error;
  const active = latestStatus === "queued" || latestStatus === "running";
  return <><section className="card">
    <h2>{stageHeading("taxonomy")}</h2>
    <p className="muted small">До двух платных запросов в Yandex на обезличенной выборке из текущего запуска. Проверьте определения перед утверждением.</p>
    <div className="row">
      <label>Лимит, ₽ <input type="number" min="0.01" max="100" step="0.01" value={cap}
        disabled={active || start.isPending} onChange={event => setCap(event.currentTarget.value)} /></label>
      <button className="btn" type="button" disabled={active || start.isPending || latest.isLoading || !(Number(cap) > 0 && Number(cap) <= 100)}
        onClick={() => start.mutate()}>Запустить подбор категорий</button>
      {job?.status === "queued" && <button className="btn" onClick={() => start.mutate()} disabled={start.isPending}>Повторить отправку в очередь</button>}
    </div>
    {error && <p className="error" role="alert">{taxonomyErrors[error.message] ?? "Не удалось обработать задачу подбора категорий."}</p>}
    {Boolean(available.data?.length) && <div className="row report-taxonomy-reuse">
      <label>Утверждённые категории другого запуска <select value={reuseId}
        disabled={active || reuse.isPending} onChange={event => setReuseId(event.currentTarget.value)}>
        <option value="">Выберите версию</option>
        {available.data?.map(item => <option key={item.id} value={item.id}>
          №{item.run_id} · {item.run_name} · {item.id.slice(0, 8)}
        </option>)}
      </select></label>
      <button className="btn" disabled={!reuseId || active || reuse.isPending} onClick={() => reuse.mutate()}>
        Скопировать категории
      </button>
    </div>}
    {Boolean(versions.data?.length) && <label className="report-category-version">Версия категорий <select value={selectedVersion}
      onChange={event => setSelectedVersion(event.currentTarget.value)}>
      <option value="">Последняя задача</option>
      {versions.data?.map(version => <option key={version.id} value={version.id}>
        {version.id.slice(0, 8)} · {taxonomyStatus[version.status]}{version.parent_id ? " · Правки" : ""}
      </option>)}
    </select></label>}
    {job && <>
      {job.reused_from ? <p role="status">{taxonomyStatus[job.status]} · Скопировано из запуска №{job.reused_from.run_id}
        {" · "}{job.reused_from.taxonomy_id.slice(0, 8)}</p> : <>
      <StageProgress label="Формирование категорий" done={job.completed_steps} total={2} />
      <p role="status">{taxonomyStatus[job.status]} · Этапов {job.completed_steps} из 2 · Записей {job.sample_size} ·
        {job.status === "running" || job.error === "provider_error" || job.error === "interrupted" ? "Израсходовано или зарезервировано" : "Израсходовано"} {number.format(job.spent_rub)} ₽ из {number.format(job.cap_rub)} ₽</p>
      </>}
      {Boolean(job.rejected_categories) && <p className="muted small">
        Категорий исключено после проверки примеров и идентификаторов: {job.rejected_categories}.
      </p>}
      {job.error && <p className="error">{job.diagnostic === "output_limit"
        ? "Ответ модели достиг лимита длины. Повторите незавершённый этап."
        : job.diagnostic === "schema_or_evidence" ? "Ответ модели не прошёл проверку формата или ссылок на примеры."
        : taxonomyErrors[job.error] ?? "Задача прервана."}</p>}
      {job.status === "failed" && ["interrupted", "provider_error", "invalid_response"].includes(job.error ?? "") &&
        <button className="btn" disabled={retry.isPending} onClick={() => retry.mutate(job.id)}>Повторить незавершённый этап</button>}
      {(job.status === "complete" || job.status === "approved") &&
        <details className="report-category-list" key={job.id}>
          <summary>Категории · {number.format(job.categories.length)}</summary>
          <CategoryEditor job={job} url={url} approving={approve.isPending}
            onApprove={() => approve.mutate(job.id)} onSaved={result => {
              setSelectedVersion("");
              client.setQueryData(key, result);
            }} />
        </details>}
    </>}
  </section>
    <SemanticPanel runId={runId} taxonomyId={job?.status === "approved" ? job.id : undefined} />
  </>;
}

type SemanticJob = {
  id: string;
  status: "queued" | "running" | "complete" | "failed";
  stage: string | null;
  classified: number;
  topics: number;
  classify_total?: number | null;
  topics_total?: number | null;
  cap_rub: number;
  spent_rub: number;
  error: string | null;
  snapshot_id: string | null;
};

function SemanticPanel({ runId, taxonomyId }: { runId: number; taxonomyId?: string }) {
  const client = useQueryClient();
  const key = ["report-semantic", runId];
  const url = `/api/reports/runs/${runId}/semantic`;
  const [cap, setCap] = useState("50");
  const latest = useQuery({
    queryKey: key,
    queryFn: () => api.get<SemanticJob | null>(url),
    refetchInterval: query => ["queued", "running"].includes(query.state.data?.status ?? "") ? 1500 : false,
  });
  const job = latest.data;
  const snapshotId = job?.snapshot_id;
  useEffect(() => {
    if (snapshotId) void client.invalidateQueries({ queryKey: ["report-snapshots"] });
  }, [client, snapshotId]);
  const submit = useMutation({
    mutationFn: (id?: string) => id
      ? api.post<SemanticJob>(`${url}/${id}/retry`, { cap_rub: Number(cap) })
      : api.post<SemanticJob>(url, { taxonomy_id: taxonomyId, cap_rub: Number(cap) }),
    onSuccess: result => client.setQueryData(key, result),
  });
  const active = job?.status === "queued" || job?.status === "running";
  const retryable = job?.status === "failed" && ["interrupted", "provider_error", "invalid_response", "budget_limit"].includes(job.error ?? "");
  const validCap = Number(cap) > 0 && Number(cap) <= 1500;
  const retryCap = job?.error === "budget_limit" ? Number(cap) > job.cap_rub : Number(cap) >= (job?.cap_rub ?? 0);
  const errors: Record<string, string> = { ...taxonomyErrors, "Increase the semantic budget": "Увеличьте лимит задачи.",
    "Approve the taxonomy first": "Утвердите категории для текущего набора данных." };
  const error = submit.error?.message ?? latest.error?.message;
  return <section className="card">
    <h2>{stageHeading("semantic", "Классификация по смыслу")}</h2>
    <p className="muted small">Платные запросы в Yandex применяют утверждённые категории и определяют темы несопоставленных строк. Готовый отчёт сохраняется отдельной версией.</p>
    {!taxonomyId && !job && <p className="muted">Утвердите категории, чтобы начать классификацию.</p>}
    {(taxonomyId || retryable) && <div className="row">
      <label>Лимит классификации, ₽ <input type="number" min="0.01" max="1500" step="0.01" value={cap}
        disabled={active || submit.isPending} onChange={event => setCap(event.currentTarget.value)} /></label>
      {taxonomyId && !retryable && <button className="btn primary" disabled={!validCap || active || submit.isPending || latest.isLoading}
        onClick={() => submit.mutate(undefined)}>Запустить классификацию</button>}
      {retryable && <button className="btn" disabled={!validCap || !retryCap || submit.isPending}
        onClick={() => submit.mutate(job.id)}>Продолжить обработку</button>}
    </div>}
    {job?.status === "queued" && <button className="btn" disabled={submit.isPending} onClick={() => submit.mutate(job.id)}>
      Повторить отправку классификации в очередь
    </button>}
    {error && <p role="alert" className="error">{errors[error] ?? "Не удалось выполнить операцию."}</p>}
    {job && <>
      <StageProgress label="Классификация записей" done={job.classified} total={job.classify_total ?? (active ? undefined : job.classified)} />
      {(job.topics_total != null || job.stage === "report_unresolved_topics") &&
        <StageProgress label="Темы несопоставленных строк" done={job.topics} total={job.topics_total ?? undefined} />}
      <p role="status">{job.status === "complete" ? "Отчёт сохранён" : taxonomyStatus[job.status]} ·
        Проверено записей {job.classified} · Проверено тем {job.topics} · {job.status === "running" || job.error === "provider_error" || job.error === "interrupted" ? "Израсходовано или зарезервировано" : "Израсходовано"} {number.format(job.spent_rub)} ₽ из {number.format(job.cap_rub)} ₽</p>
      {job.stage && active && <p className="muted">{semanticSteps[job.stage]}</p>}
      {job.error && <p className="error">{taxonomyErrors[job.error] ?? "Задача прервана."}</p>}
      {job.snapshot_id && <p className="muted">Версия отчёта {job.snapshot_id.slice(0, 8)}</p>}
    </>}
  </section>;
}

function DraftPanel({ runId }: { runId: number }) {
  const queryClient = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.post<SavedSnapshot>(`/api/reports/runs/${runId}/draft`),
    onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["report-snapshots"] }); },
  });
  const readiness = useMutation({
    mutationFn: () => api.get<SemanticReadiness>(`/api/reports/runs/${runId}/semantic-readiness`),
  });
  return <section className="card" aria-labelledby="report-draft-title">
    <div className="row">
      <h2 id="report-draft-title">Формирование черновика</h2>
      <span className="spacer" />
      <button className="btn primary" disabled={create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? "Формирование…" : "Сформировать черновик"}
      </button>
    </div>
    <p className="muted small">Расчёт использует строки из однозначных ячеек и результаты восстановления. Типы продуктов определяются по точным соответствиям.</p>
    {create.isPending && <StageProgress label="Формирование черновика" />}
    {create.isSuccess && <><StageProgress label="Формирование черновика" done={1} total={1} /><p role="status">Черновик сохранён.</p></>}
    {create.isError && <p className="error" role="alert">
      {(create.error instanceof ApiError && draftErrors[create.error.message]) || "Не удалось сформировать черновик."}
    </p>}
    <button className="btn" disabled={readiness.isPending} onClick={() => readiness.mutate()}>
      {readiness.isPending ? "Проверка…" : "Проверить готовность к классификации"}
    </button>
    {readiness.error && <p className="error" role="alert">
      {draftErrors[readiness.error.message] ?? "Не удалось проверить готовность."}
    </p>}
    {readiness.data && <div role="status">
      <p>Работ с данными {readiness.data.corpus.works} · Строк {readiness.data.corpus.rows} ·
        Уникальных записей для классификации {readiness.data.corpus.records}</p>
      <ul>{readiness.data.steps.map(step => <li key={step.stage}>
        {semanticSteps[step.stage]} · {step.model_id
          ? `${step.model_id}, промпт версии ${step.prompt_version}`
          : "Требуется доступная модель и опубликованный промпт"}
      </li>)}</ul>
    </div>}
  </section>;
}

function TableScanPanel({ runId, executionId }: { runId: number; executionId: string }) {
  const queryClient = useQueryClient();
  const queryKey = ["report-table-scan", runId, executionId];
  const url = `/api/reports/runs/${runId}/table-scan`;
  const progress = useQuery({
    queryKey,
    queryFn: () => api.get<TableScan | null>(url),
    refetchInterval: query => ["queued", "scanning"].includes(query.state.data?.status ?? "") ? 1000 : false,
  });
  const start = useMutation({
    mutationFn: () => api.post<TableScan>(url),
    onSuccess: value => queryClient.setQueryData(queryKey, value),
  });
  const current = progress.data;
  const failures = Object.entries(current?.failures ?? {});
  return <><section className="card" aria-labelledby="report-scan-title">
    <div className="row">
      <h2 id="report-scan-title">{stageHeading("scan")}</h2>
      <span className="spacer" />
      {!(current?.status === "complete" && !failures.length) && <button className="btn"
        disabled={progress.isLoading || start.isPending || current?.status === "scanning"} onClick={() => start.mutate()}>
        {current?.status === "queued" ? "Повторить отправку" :
          current ? "Повторить извлечение" : "Извлечь таблицы"}
      </button>}
    </div>
    <p className="muted small">Fedlab сверяет хеш каждого PDF и ищет таблицы и строки для дальнейшей проверки. Вызовов модели на этом этапе нет.</p>
    <div aria-live="polite">
      {progress.isError && <p className="error">Не удалось прочитать состояние извлечения.</p>}
      {start.isError && <p className="error">Не удалось запустить извлечение. Проверьте подготовку исходных данных.</p>}
      {current && <>
        <p>{({ queued: "В очереди", scanning: "Извлечение выполняется", complete: "Извлечение завершено", failed: "Извлечение прервано" })[current.status]}
          {" · "}Обработано работ: {current.processed} из {current.total}</p>
        <StageProgress label="Обработано работ" total={current.total} done={current.processed} />
        <p className="small">Успешно: {current.successful} · Слайдов-кандидатов: {current.candidate_slides}
          {" · "}Строк-кандидатов: {current.candidate_rows}</p>
        {current.error === "queue_unavailable" && <p className="error">Очередь анализа недоступна.</p>}
        {failures.length > 0 && <ul className="small">{failures.map(([code, count]) =>
          <li key={code}>{scanFailures[code] ?? "Ошибка обработки"}: {count}</li>)}</ul>}
      </>}
    </div>
  </section>
  {current?.status === "complete" && Boolean(current.successful) &&
    <>
      <RecoveryPanel runId={runId} executionId={executionId} />
      <TaxonomyPanel runId={runId} />
      <DraftPanel runId={runId} />
    </>}</>;
}

const sourceErrors: Record<string, string> = {
  pilot_works_missing: "Часть выбранных работ больше недоступна.",
  queue_unavailable: "Очередь анализа недоступна. Повторите подготовку.",
  source_run_missing: "Исходная проверка удалена.",
  interrupted: "Подготовка прервана. Её можно повторить.",
  source_read_failed: "Не удалось прочитать исходные данные. Повторите подготовку.",
};

function PreparationPanel({ runId }: { runId: number }) {
  const queryClient = useQueryClient();
  const queryKey = ["report-preparation", runId];
  const url = `/api/reports/runs/${runId}/preparation`;
  const progress = useQuery({
    queryKey,
    queryFn: () => api.get<SourcePreparation | null>(url),
    refetchInterval: query => {
      const status = query.state.data?.status;
      return status === "queued" || status === "preparing" ? 1000 : false;
    },
  });
  const current = progress.data;
  const [pilotInput, setPilotInput] = useState<string>();
  const pilotText = pilotInput ?? current?.pilot_team_ids?.join(", ") ?? "";
  const parts = pilotText.trim() ? pilotText.trim().split(/[\s,]+/) : [];
  const invalidPilot = parts.length > 15 || parts.some(part => !/^[1-9]\d*$/.test(part) || !Number.isSafeInteger(Number(part)));
  const start = useMutation({
    mutationFn: () => api.post<SourcePreparation>(url, { team_ids: parts.length ? parts.map(Number) : null }),
    onSuccess: value => queryClient.setQueryData(queryKey, value),
  });
  const busy = start.isPending || current?.status === "preparing";
  return <><section className="card" aria-labelledby="report-preparation-title">
    <h2 id="report-preparation-title">{stageHeading("prepare")}</h2>
    <div className="row">
      <label className="report-pilot-field">Пилотная выборка · идентификаторы команд
        <input value={pilotText} onChange={event => setPilotInput(event.currentTarget.value)}
          disabled={busy || current?.status === "queued"} placeholder="Например, 101, 102, 103" />
      </label>
      <button className="btn" onClick={() => start.mutate()} disabled={busy || progress.isLoading || invalidPilot}>
        {current?.status === "queued" ? "Повторить отправку" :
          current ? "Повторить подготовку" : "Подготовить исходные данные"}
      </button>
    </div>
    <p className="muted small">Укажите до 15 идентификаторов через запятую. Пустое поле включает все работы запуска.</p>
    {invalidPilot && <p className="error">Укажите от 1 до 15 целых положительных идентификаторов.</p>}
    <p className="muted small">Fedlab фиксирует состав работ и версию ведомости Moodle. Извлечение таблиц и вызовы модели на этом этапе не выполняются.</p>
    <div aria-live="polite">
      {progress.isError && <p className="error">Не удалось прочитать состояние подготовки.</p>}
      {start.isError && <p className="error">{start.error instanceof ApiError && start.error.status === 409
        ? "Дождитесь окончания текущей обработки." : start.error instanceof ApiError && start.error.status === 422
          ? "Проверьте, что все выбранные команды имеют работы в этом запуске." : "Не удалось поставить подготовку в очередь."}</p>}
      {current && <StageProgress label="Подготовка исходных данных" total={2}
        done={current.status === "ready" ? 2 : current.phase === "worksheet" ? 1 : 0} />}
      {current?.status === "queued" && <p>В очереди</p>}
      {current?.status === "preparing" && <p>{current.phase === "worksheet" ? "Проверяется ведомость Moodle…" : "Проверяется состав работ…"}</p>}
      {current?.status === "failed" && <p className="error">{sourceErrors[current.error ?? ""] ?? "Ошибка подготовки."}</p>}
      {current?.status === "ready" && <>
        <p>Подготовка завершена · Работ: {current.works} · Допущено к анализу: {current.eligibility?.eligible ?? 0}</p>
        <p className="muted small">Допущенные работы с зафиксированным хешем: {current.eligible_with_hash ?? 0}.
          Ведомость Moodle: {current.worksheet_available ? "версия зафиксирована" : "не найдена"}.</p>
      </>}
    </div>
  </section>
  {current?.status === "ready" && Boolean(current.eligible_with_hash) &&
    <TableScanPanel key={current.execution_id} runId={runId} executionId={current.execution_id} />}</>;
}

type TopicEntry = ReportSnapshot["diagnostics"][number];

function topicCounts(entries: TopicEntry[]) {
  return {
    rows: new Set(entries.map(entry => entry.rowId)).size,
    works: new Set(entries.flatMap(entry => entry.teamId == null ? [] : [entry.teamId])).size,
    missingSources: new Set(entries.filter(entry => entry.teamId == null).map(entry => entry.rowId)).size,
  };
}

function groupTopics(entries: TopicEntry[], key: "group" | "metric") {
  const groups = new Map<string, TopicEntry[]>();
  for (const entry of entries) {
    const current = groups.get(entry[key]);
    if (current) current.push(entry);
    else groups.set(entry[key], [entry]);
  }
  return groups;
}

function topicBranchStats(entries: TopicEntry[]) {
  const counts = topicCounts(entries);
  const known = counts.missingSources ? (counts.works ? ` · Работ: не менее ${counts.works}` : "") : ` · Работ: ${counts.works}`;
  return `Строк: ${counts.rows} · Случаев: ${entries.length}${known}`;
}

function diagnosticRatio({ value, total }: { value: number; total: number | null }) {
  return total && value <= total
    ? `${percent.format(value / total)} · ${number.format(value)} из ${number.format(total)}`
    : number.format(value);
}

function UnstructuredTopics({ entries, coverage }: {
  entries: TopicEntry[]; coverage: NonNullable<ReportSnapshot["unresolvedCoverage"]>;
}) {
  const workRatio = coverage.missingSourceRows
    ? coverage.works.value ? `Не менее ${diagnosticRatio(coverage.works)}` : "Не определено"
    : diagnosticRatio(coverage.works);
  return <details className="card">
    <summary>Несопоставленные показатели · детальная диагностика</summary>
    <dl className="report-topic-stats">
      <div><dt>Работы хотя бы с одним несопоставлением</dt><dd>{workRatio}</dd></div>
      <div><dt>Строки хотя бы с одним несопоставлением</dt><dd>{diagnosticRatio(coverage.rows)}</dd></div>
      <div><dt>Несопоставленные пары «строка × показатель»</dt><dd>{diagnosticRatio(coverage.pairs)}</dd></div>
      <div><dt>Несопоставленные пары с предложенной темой</dt><dd>{diagnosticRatio(coverage.pairsWithTopics)}</dd></div>
      <div><dt>Строки с предложенной темой</dt><dd>{diagnosticRatio(coverage.rowsWithTopics)}</dd></div>
    </dl>
    <p className="muted small">Доли работ и строк рассчитаны от их общего числа. Доли пар рассчитаны от числа проверяемых показателей по всем строкам. Строка может учитываться в нескольких парах. Предложенные темы не входят в рейтинги и доли категорий.</p>
    {coverage.missingSourceRows > 0 && <p className="muted small">Для {coverage.missingSourceRows} строк в сохранённой версии отсутствует связь с работой.</p>}
    <div className="report-topic-tree">
      {[...groupTopics(entries, "group")].map(([group, groupEntries]) => <details key={group}>
        <summary><strong>{groupEntries[0].groupLabel}</strong> · {topicBranchStats(groupEntries)}</summary>
        {[...groupTopics(groupEntries, "metric")].map(([metric, metricEntries]) => <details key={metric}>
          <summary><strong>{metricEntries[0].metricLabel}</strong> · {topicBranchStats(metricEntries)}</summary>
          {metricEntries.map(item => <details key={item.rowId}>
            <summary>{item.topics[0]?.name ?? item.status}
              {item.teamId != null && <span className="muted small"> · Команда №{item.teamId}</span>}
              {item.sourceSlide != null && <span className="muted small"> · Слайд {item.sourceSlide}</span>}
            </summary>
            {item.topics.length > 0 && <ol>{item.topics.map(topic => <li key={topic.name}><strong>{topic.name}</strong>
              <p>Слайд {topic.slide}: «{topic.quote}»</p></li>)}</ol>}
            <p className="muted small">Идентификатор строки <code>{item.rowId}</code></p>
          </details>)}
        </details>)}
      </details>)}
    </div>
  </details>;
}

function EvidenceCoverage({ coverage }: { coverage: NonNullable<ReportSnapshot["evidenceCoverage"]> }) {
  return <section className="card">
    <h2>Охват извлечения</h2>
    <p className="muted small">Здесь считаются работы отдельно для каждой таблицы. В итог «Без проверенных строк»
      входят нечитаемые работы, ошибки разбора и прочие случаи. В прочих случаях таблица могла отсутствовать, её строки
      могли не пройти проверку по источнику или остаться на дополнительный разбор.</p>
    <div className="tscroll"><table>
      <thead><tr><th>Таблица</th><th>Всего работ</th><th>Работ с проверенными строками</th><th>Без проверенных строк, всего</th>
        <th>Из них нечитаемых</th><th>Из них с ошибкой разбора</th><th>Из них прочие случаи</th>
        <th>Строк в рейтингах</th><th>Исключено строк</th><th>Восстановлено строк</th></tr></thead>
      <tbody>{coverage.tables.map(table => <tr key={table.key}><th scope="row">{table.name}</th>
        <td>{table.total}</td><td>{table.withRows}</td><td>{table.withoutRows}</td>
        <td>{table.unreadable}</td><td>{table.invalid}</td><td>{table.otherWithoutRows}</td>
        <td>{table.rows}</td><td>{table.excluded}</td><td>{table.restored}</td></tr>)}</tbody>
    </table></div>
    <p>На дополнительный разбор отложено {number.format(coverage.deferred)} сочетаний работы, слайда и таблицы.</p>
    <details>
      <summary>Охват полей</summary>
      <p className="muted small">Здесь считаются поля внутри проверенных строк. «Пустых» показывает строки
        без извлечённого значения. «Скрытых» показывает строки, где часть текста или всё значение заменены меткой защиты данных.
        Строка с пустой «Проблемой» может иметь заполненную «Причину» и входит в знаменатели обоих рейтингов.</p>
      <div className="tscroll"><table>
        <thead><tr><th>Таблица</th><th>Исходное поле</th><th>Проверенных строк</th><th>Пустых</th><th>Скрытых</th><th>С доступным текстом</th></tr></thead>
        <tbody>{coverage.tables.flatMap(table => table.fields.map(field => <tr key={`${table.key}/${field.field}`}>
          <td>{table.name}</td><th scope="row">{field.name}</th><td>{table.rows}</td>
          <td>{field.missing}</td><td>{field.protected}</td><td>{table.rows - field.missing - field.protected}</td></tr>))}</tbody>
      </table></div>
    </details>
  </section>;
}

function RowMatchCoverage({ coverage }: { coverage: NonNullable<ReportSnapshot["rowMatchCoverage"]> }) {
  const groupTable = (heading: string, rows: typeof coverage.tables) => <div className="tscroll"><table>
    <thead><tr><th scope="col">{heading}</th><th scope="col">Всего строк</th>
      <th scope="col">Сопоставлены хотя бы раз</th><th scope="col">Без совпадений</th><th scope="col">Охват</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.key}><th scope="row">{row.name}</th>
      <td>{number.format(row.rows)}</td><td>{number.format(row.matched)}</td><td>{number.format(row.unmatched)}</td>
      <td>{row.rows ? percent.format(row.matched / row.rows) : "—"}</td></tr>)}</tbody>
  </table></div>;

  const { works, overall } = coverage;
  return <section id="report-coverage" className="card" aria-labelledby="report-coverage-title">
    <h2 id="report-coverage-title">КПЭ охвата</h2>
    <dl className="report-topic-stats">
      {works && <>
        <div><dt>Работы с хотя бы одним попаданием</dt><dd>{diagnosticRatio({ value: works.matched, total: works.total })}</dd></div>
        <div><dt>Работы без единого попадания</dt><dd>{diagnosticRatio({ value: works.unmatched, total: works.total })}</dd></div>
      </>}
      <div><dt>Строки с хотя бы одним попаданием</dt><dd>{diagnosticRatio({ value: overall.matched, total: overall.rows })}</dd></div>
      <div><dt>Строки без единого попадания</dt><dd>{diagnosticRatio({ value: overall.unmatched, total: overall.rows })}</dd></div>
    </dl>
    <p className="muted small">Строка засчитывается при совпадении хотя бы по одному основному показателю.
      Работа засчитывается при наличии хотя бы одной такой строки. Долю работ считаем от всего запуска,
      включая работы без проверенных строк.</p>
    {groupTable("Таблица", [coverage.overall, ...coverage.tables])}
    {coverage.byBank.length > 0 && <details>
      <summary>Охват строк по банкам</summary>
      {groupTable("Банк", coverage.byBank)}
    </details>}
  </section>;
}

export default function ReportPage({ admin, runId, live, reports, layoutLoading }: {
  admin: boolean;
  runId: number | undefined;
  live: boolean;
  reports: UseQueryResult<SavedSnapshot[]>;
  layoutLoading: boolean;
}) {
  const [selectedMetric, setSelectedMetric] = useState("");
  const { hash, key } = useLocation();
  const scrolledLocation = useRef<string>();
  const savedId = reports.data?.find(report => report.source_run_id === runId)?.id;
  const report = useQuery({
    queryKey: ["report-snapshot", savedId, admin], enabled: Boolean(savedId),
    queryFn: async () => parseReportSnapshot(await api.get<unknown>(
      `/api/reports/snapshots/${encodeURIComponent(savedId!)}?include_row_coverage=true`,
    )),
  });
  const snapshot = report.data;
  const loadingAnchor = layoutLoading || reports.isLoading || report.isLoading;
  useEffect(() => {
    if (loadingAnchor || scrolledLocation.current === key || (hash !== "#report" && hash !== "#report-coverage")) return;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(hash.slice(1)) ?? document.getElementById("report");
      target?.scrollIntoView();
      scrolledLocation.current = key;
    });
    return () => cancelAnimationFrame(frame);
  }, [hash, key, loadingAnchor]);
  const metric = snapshot?.metrics.find(item => item.path === selectedMetric) ?? snapshot?.metrics[0];
  const showMechanisms = metric?.rows.some(row => row.workCount !== undefined);
  const showExamples = metric?.rows.some(row => row.exampleCount !== undefined);
  const tiles: [string, number][] = snapshot ? [
    ["Команды", snapshot.teams], ["Работы", snapshot.works], ["Участники", snapshot.students],
    ["Участники с регионом РОО/БГ", snapshot.studentsWithRegion],
  ] : [];
  return <section className="report-page" lang="ru">
    <div className="row">
      <h1>Аналитический отчёт</h1>
      {admin && <Link to="/manual#report-manual">Инструкция по отчёту</Link>}
    </div>
    {(reports.isLoading || reports.isError || report.isLoading || report.isError ||
      (reports.isSuccess && !savedId)) && <div className="card">
      {reports.isLoading && <p className="muted" role="status">Загрузка списка отчётов…</p>}
      {reports.isError && <p className="error" role="alert">Не удалось загрузить список отчётов.</p>}
      {report.isLoading && <p className="muted" role="status">Загрузка отчёта…</p>}
      {report.isError && <p className="error" role="alert">Не удалось открыть отчёт.</p>}
      {reports.isSuccess && !savedId &&
        <p className="muted">{runId === undefined ? "Нет готовых отчётов." : "Для этой проверки пока нет готового отчёта."}</p>}
    </div>}
    {snapshot?.rowMatchCoverage && <RowMatchCoverage coverage={snapshot.rowMatchCoverage} />}
    {admin && live && runId !== undefined && <WholePipeline key={`pipeline-${runId}`} runId={runId} />}
    {snapshot && savedId && <section className="card">
      <div className="row">
        <h3>Готовый отчёт</h3>
        <a className="btn" href={`/api/reports/snapshots/${encodeURIComponent(savedId)}/download/xlsx`}>Скачать Excel</a>
        <a className="btn" href={`/api/reports/snapshots/${encodeURIComponent(savedId)}/download/docx`}>Скачать Word</a>
      </div>
      {admin && <details className="report-snapshot-details">
        <summary>Сведения о версии отчёта</summary>
        <dl>
          <dt>Проверка</dt><dd>№{snapshot.runId}</dd>
          <dt>Тип отчёта</dt>
          <dd>{snapshot.semantic ? "Отчёт с классификацией по смыслу" : snapshot.exactAliasesOnly ? "Черновик отчёта" :
            snapshot.draft ? "Пилотный отчёт" : "Сохранённый отчёт"}</dd>
          <dt>Идентификатор отчёта</dt><dd><code>{snapshot.snapshotId}</code></dd>
          {snapshot.pilotWorks > 0 && <><dt>Работ в пилотной выборке</dt><dd>{snapshot.pilotWorks}</dd></>}
          {snapshot.rosterVersion && <><dt>Версия реестра участников</dt><dd><code>{snapshot.rosterVersion}</code></dd></>}
          {snapshot.glossaryVersion && <><dt>Версия справочника вузов и офисов</dt><dd><code>{snapshot.glossaryVersion}</code></dd></>}
        </dl>
        {snapshot.exactAliasesOnly && <p className="muted small">Черновая классификация по точным соответствиям. Остальные формулировки остаются несопоставленными.</p>}
      </details>}
    </section>}
    {admin && live && runId !== undefined && <PreparationPanel key={`preparation-${runId}`} runId={runId} />}
    {snapshot && <>
      <div className="tiles">
        {tiles.map(([label, value]) =>
          <div className="tile" key={label}><div className="tile-label">{label}</div><div className="tile-value">{number.format(value)}</div></div>)}
      </div>
      <h2>Участие</h2>
      {admin && snapshot.rosterWithoutWorksheet && <p className="muted small">Реестр подключён, но в ведомости Moodle нет данных для сопоставления с командами.</p>}
      {admin && snapshot.hasWorksheet && snapshot.students === 0 &&
        <p className="muted small">Ведомость Moodle не связала участников с командами выбранной проверки.</p>}
      {admin && (snapshot.noUniversityRoster || snapshot.noOfficeGlossary) && <div className="card">
        {snapshot.noUniversityRoster && <p>Для этого отчёта нет сведений о вузах. Подключите реестр участников к проверке.</p>}
        <p>Для разбивки по регионам и округам нужны сведения о вузах и активный справочник офисов РОО/БГ.</p>
        <p>Настройте источники и сформируйте новую версию отчёта. <Link to="/settings">Настройки</Link></p>
      </div>}
      <ParticipationCharts data={snapshot} />
      <ParticipationTable title="Вузы" name="Вуз" rows={snapshot.universities} />
      <ParticipationTable title="Регионы офисов ВТБ" name="Регион" rows={snapshot.regions} geography />
      <ParticipationTable title="Федеральные округа" name="Федеральный округ" rows={snapshot.districts} geography />
      {snapshot.evidenceCoverage && <EvidenceCoverage coverage={snapshot.evidenceCoverage} />}
      <section className="card">
        <h2>Результаты анализа таблиц</h2>
        {tableSections.map(section => <section key={section.id}>
          <h3>{section.title}</h3>
          <div className="report-chart-grid">{snapshot.metrics.filter(item => {
            const path = item.path.split("/");
            return path[0] === section.id && path.length === 2;
          }).map(item => <ReportBars key={item.path} title={`Топ‑5 · ${item.title.split(" / ")[1]}`}
            rows={item.rows.filter(row => row.count > 0).slice(0, 5)} max={item.denominator}
            detail={`В группе ${number.format(item.denominator)} строк · Без категории ${number.format(item.unresolved)}`} />)}
          </div>
        </section>)}
        {snapshot.bankExclusivity.length > 0 && <details>
          <summary>Проблемы, отмеченные только у одного банка</summary>
          <p className="muted small">Список составлен по проверенным строкам отчёта и зависит от охвата по банкам.</p>
          <div className="tscroll"><table>
            <thead><tr><th scope="col">Банк</th><th scope="col">Всего строк</th>
              <th scope="col">Без категории проблемы</th><th scope="col">Категории</th></tr></thead>
            <tbody>{snapshot.bankExclusivity.map(bank => <tr key={bank.bank}>
              <th scope="row">{bank.bank}</th><td>{bank.rows}</td><td>{bank.unresolved}</td>
              <td>{bank.categories.join(", ") || "—"}</td>
            </tr>)}</tbody>
          </table></div>
        </details>}
        <div className="row"><label htmlFor="report-metric">Показатель</label>
          <select id="report-metric" value={metric?.path ?? ""} onChange={event => setSelectedMetric(event.currentTarget.value)} style={{ maxWidth: "100%", minWidth: 0 }}>
            {snapshot.metrics.map(item => <option key={item.path} value={item.path}>{item.title}</option>)}
          </select>
        </div>
        {metric && <>
          <p>Всего строк {number.format(metric.denominator)} · С категорией {number.format(metric.denominator - metric.unresolved)}
            {" · "}Без категории {number.format(metric.unresolved)}</p>
          {metric.unmatchedSource && <p className="muted small">Среди строк без категории поле пустое у {number.format(metric.unmatchedSource.missing)},
            {" "}содержит скрытый текст у {number.format(metric.unmatchedSource.protected)},
            {" "}а текст доступен у {number.format(metric.unmatchedSource.withText)}.</p>}
          <details>
            <summary>Как читать рейтинг</summary>
            <p className="muted small">Строка без категории уже входит в группу. Пустое или скрытое поле, недостаточно
              конкретная формулировка или отсутствие подходящей категории могут оставить строку без категории по этому показателю.
              Например, строка с распознанной дебетовой картой и пустым полем «Проблема» засчитывается по типу продукта.</p>
            <p className="muted small">Сумма по категориям для этого показателя составляет {number.format(metric.rows.reduce((total, row) => total + row.count, 0))}.
              Строка с несколькими категориями входит в эту сумму несколько раз. Доля категории рассчитана от всех строк группы.</p>
          </details>
          <div className="tscroll"><table>
            <thead><tr><th scope="col">Место</th><th scope="col">Категория</th><th scope="col">Определение</th>
              {showMechanisms && <><th scope="col">Механики</th><th scope="col">Работы</th></>}
              <th scope="col">{showMechanisms ? "Продукты" : "Строки"}</th><th scope="col">Доля</th>
              {showExamples && <th scope="col">Примеры</th>}</tr></thead>
            <tbody>{metric.rows.map(row => <tr key={row.id}><td>{row.rank}</td><th scope="row">{row.name}</th>
              <td>{row.definition || "—"}</td>
              {showMechanisms && <><td>{row.mechanisms.join(" · ") || "—"}</td><td>{row.workCount ?? "—"}</td></>}
              <td>{row.count}</td><td>{row.share === null ? "—" : percent.format(row.share / 100)}</td>
              {showExamples && <td>{row.examples.length ? <details>
                <summary>{row.exampleCount} из {row.availableExamples}</summary>
                <ol>{row.examples.map(example => <li key={example.rowId}>
                  {example.productType && <strong>{example.productType} · </strong>}
                  {example.text} <span className="muted small">Команда №{example.teamId}, слайд {example.slide}</span>
                </li>)}</ol>
              </details> : row.exampleCount === undefined ? "—" : `${row.exampleCount} из ${row.availableExamples}`}</td>}
            </tr>)}
            {!metric.rows.length && <tr><td colSpan={5} className="muted">Категории по этому показателю не определены.</td></tr>}
            </tbody>
          </table></div>
        </>}
      </section>
      {admin && snapshot.unresolvedCoverage && snapshot.diagnostics.length > 0 &&
        <UnstructuredTopics entries={snapshot.diagnostics} coverage={snapshot.unresolvedCoverage} />}
    </>}
  </section>;
}
