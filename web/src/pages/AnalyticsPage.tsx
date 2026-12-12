import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import type { Analytics, Bin, Run, TopRow } from "../types";
import BarChart from "../components/BarChart";
import ReportPage, { type SavedSnapshot } from "./ReportPage";

const fmt = (n: number | null | undefined, suffix = "") => (n == null ? "–" : `${n}${suffix}`);

function Tile({ label, value, hint, hl }: { label: string; value: string; hint?: string; hl?: boolean }) {
  return <div className={`tile${hl ? " hl" : ""}`} title={hint}><div className="tile-label">{label}</div><div className="tile-value">{value}</div></div>;
}

function TopTable({ title, rows, runId }: { title: string; rows: TopRow[]; runId: number }) {
  return (
    <div className="card">
      <h3>{title}</h3>
      <div className="tscroll"><table><thead><tr><th>#</th><th>Work</th><th>Grade</th><th>Length, chars</th><th>AI prob.</th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={r.id}><td>{i + 1}</td><td><Link to={`/runs/${runId}/teams/${r.id}`}>{r.name}</Link></td><td><strong>{r.grade}</strong></td>
            <td>{fmt(r.chars)}</td><td>{r.ai != null ? `${Math.round(r.ai * 100)}%` : "–"}</td></tr>))}
          {rows.length === 0 && <tr><td colSpan={5} className="muted">No graded works yet.</td></tr>}</tbody></table></div>
    </div>
  );
}

export default function AnalyticsPage({ admin }: { admin: boolean }) {
  const [selectedRunId, setSelectedRunId] = useState<number>();
  const { hash, key, search } = useLocation();
  const reportSection = useRef<HTMLElement>(null);
  const scrolledLocation = useRef<string>();
  const localAdmin = admin && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<Run[]>("/api/runs") });
  const reports = useQuery({
    queryKey: ["report-snapshots", "latest", admin],
    queryFn: () => api.get<SavedSnapshot[]>("/api/reports/snapshots?latest=true"),
  });
  const localSnapshots = useQuery({
    queryKey: ["report-snapshots", "local"], enabled: localAdmin,
    queryFn: () => api.get<SavedSnapshot[]>("/api/reports/snapshots"),
  });
  const liveRuns = runs.data ?? [];
  const liveIds = new Set(liveRuns.map(run => run.id));
  const archived = new Map<number, SavedSnapshot>();
  // Local administrators can open archived reports from another instance.
  if (localAdmin && runs.isSuccess) for (const report of [...(reports.data ?? []), ...(localSnapshots.data ?? [])]) {
    if (!liveIds.has(report.source_run_id) && !archived.has(report.source_run_id)) {
      archived.set(report.source_run_id, report);
    }
  }

  const requestedRun = selectedRunId ?? Number(new URLSearchParams(search).get("run"));
  const runId = liveIds.has(requestedRun) || archived.has(requestedRun)
    ? requestedRun : liveRuns[0]?.id ?? archived.keys().next().value;
  const live = runId !== undefined && liveIds.has(runId);
  const displayReports = localAdmin && reports.isSuccess && !reports.data.some(report => report.source_run_id === runId)
    ? localSnapshots : reports;
  const analytics = useQuery({
    queryKey: ["analytics", runId], enabled: live,
    queryFn: () => api.get<Analytics>(`/api/analytics?run_id=${runId}`),
  });
  const d = live ? analytics.data : undefined;
  const waitingForRuns = runs.isLoading || (localAdmin && !liveRuns.length && (reports.isLoading || localSnapshots.isLoading));

  // The statistics can shift the report after the initial fragment navigation.
  const loading = waitingForRuns || analytics.isLoading;
  useEffect(() => {
    if (hash === "#report" && !loading && scrolledLocation.current !== key) {
      reportSection.current?.scrollIntoView();
      scrolledLocation.current = key;
    }
  }, [hash, key, loading]);

  return (
    <>
      <section className="page-section">
        <div className="row"><h1 style={{ margin: ".5rem 0" }}>Analytics</h1><span className="spacer" />
          <label htmlFor="analytics-run">Run</label>
          <select id="analytics-run" value={runId ?? ""} disabled={runId === undefined}
            onChange={event => setSelectedRunId(Number(event.currentTarget.value))}>
            {runId === undefined && <option value="">{waitingForRuns ? "Loading…" : "No runs available"}</option>}
            {liveRuns.map((run, i) => <option key={run.id} value={run.id}>#{run.id} {run.name}{i === 0 ? " (latest)" : ""}</option>)}
            {archived.size > 0 && <optgroup label="Local archived reports">
              {[...archived].map(([id, report]) => <option key={id} value={id}>#{id} {report.name}</option>)}
            </optgroup>}
          </select>
        </div>
        {loading && <p className="muted">Loading…</p>}
        {(runs.isError || analytics.isError) && <p className="error">{String(runs.error ?? analytics.error)}</p>}
        {runId !== undefined && !live && <p className="muted">Grading statistics are unavailable for this archived run.</p>}
        {d?.run && d.kpi && (
          <>
            <div className="tiles">
              <Tile label="Teams (works)" value={String(d.kpi.teams)} />
              <Tile label="Members" value={fmt(d.kpi.members)} hint="Rows of the Moodle worksheet whose Group is one of these teams. Empty when no worksheet was uploaded." />
              <Tile label="Graded" value={String(d.kpi.graded)} />
              <Tile label="Disqualified" value={String(d.kpi.disqualified)} hint="Failed the technical filter or removed for content (grade 0)." />
              <Tile label="Not graded yet" value={String(d.kpi.not_graded)} />
              <Tile hl label="Average grade" value={fmt(d.kpi.avg_grade)} hint="Mean of graded works (disqualified works excluded)." />
              <Tile label="Median grade" value={fmt(d.kpi.median_grade)} />
              <Tile hl label="Money spent" value={`${d.kpi.spent_rub.toFixed(2)} ₽`} hint="Grading + AI detection + OCR for this run." />
              <Tile label="Per work" value={d.kpi.cost_per_work_rub == null ? "–" : `${d.kpi.cost_per_work_rub} ₽`} />
            </div>
            <div className="charts">
              <BarChart title="Distribution of grades" subtitle="Graded works only, grade out of 100 in steps of 10" unit="works" bins={d.grade_hist ?? []}
                xLabel={(b: Bin) => `${b.from}–${b.to}`} tipTitle={(b: Bin) => `Grade ${b.from}–${b.to}`} />
              <BarChart title="Distribution of lengths" subtitle={`Characters with spaces, steps of 2 000 · ${d.over_limit ?? 0} work(s) over the ${d.char_limit} limit`} unit="works" bins={d.length_hist ?? []}
                xLabel={(b: Bin) => `${b.from / 1000}–${(b.to + 1) / 1000}k`} tipTitle={(b: Bin) => `${b.from.toLocaleString()}–${b.to.toLocaleString()} chars`}
                limitAt={d.char_limit && d.length_hist ? { index: d.char_limit / 2000, label: `limit ${d.char_limit.toLocaleString()}` } : undefined} />
            </div>
            <div className="charts">
              <TopTable title="Top 5 best works" rows={d.top ?? []} runId={d.run.id} />
              <TopTable title="5 lowest graded works" rows={d.bottom ?? []} runId={d.run.id} />
            </div>
          </>
        )}
      </section>
      <section className="page-section" id="report" ref={reportSection}>
        <ReportPage key={runId} admin={admin} runId={runId} live={live} reports={displayReports} />
      </section>
    </>
  );
}
