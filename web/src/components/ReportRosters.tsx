import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

type Counts = { participants: number; with_university: number; multiple_labels: number };
type Version = Counts & { id: string; name: string };
type Run = { id: number; name: string };

export default function ReportRosters() {
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<Run[]>("/api/runs") });
  const [runId, setRunId] = useState("");
  return <section className="card">
    <h2>Participant rosters</h2>
    <p>Attach university affiliations to an existing run. Report gets team membership from the run’s Moodle worksheet.</p>
    <label>Run <select value={runId} onChange={(event) => setRunId(event.target.value)}>
      <option value="">Select a run</option>
      {runs.data?.map((run) => <option key={run.id} value={run.id}>#{run.id} · {run.name}</option>)}
    </select></label>
    {runs.isError && <p role="alert" className="error">Could not load runs.</p>}
    {runId && <RunRoster key={runId} runId={runId} />}
  </section>;
}

function RunRoster({ runId }: { runId: string }) {
  const endpoint = `/api/settings/report-rosters/${runId}`;
  const queryKey = ["report-rosters", runId];
  const client = useQueryClient();
  const versions = useQuery({
    queryKey,
    queryFn: () => api.get<{ active_id: string | null; versions: Version[] }>(endpoint),
  });
  const [questionnaire, setQuestionnaire] = useState<File>();
  const [championship, setChampionship] = useState<File>();
  const [name, setName] = useState("");
  const [counts, setCounts] = useState<Counts>();
  const upload = useMutation({
    mutationFn: (preview: boolean) => {
      const body = new FormData();
      if (questionnaire) body.append("questionnaire", questionnaire);
      if (championship) body.append("championship", championship);
      body.append("name", name.trim());
      body.append("preview", String(preview));
      return api.upload<Counts | Version>(endpoint, body);
    },
    onSuccess: (result, preview) => {
      if (preview) setCounts(result);
      else void client.invalidateQueries({ queryKey });
    },
  });
  const activation = useMutation({
    mutationFn: (id: string) => api.put(`${endpoint}/${id}/activate`, {}),
    onSuccess: () => client.invalidateQueries({ queryKey }),
  });

  return <>
    <div className="row">
      <label>Questionnaire CSV <input type="file" accept=".csv" disabled={upload.isPending}
        onChange={(event) => { setQuestionnaire(event.target.files?.[0]); setCounts(undefined); upload.reset(); }} /></label>
      <label>Championship workbook <input type="file" accept=".xlsx" disabled={upload.isPending}
        onChange={(event) => { setChampionship(event.target.files?.[0]); setCounts(undefined); upload.reset(); }} /></label>
      <button className="btn" type="button" disabled={upload.isPending || !(questionnaire || championship)}
        onClick={() => upload.mutate(true)}>Preview roster</button>
    </div>
    {counts && <div>
      <p>Participants {counts.participants} · With university {counts.with_university} · Multiple university labels {counts.multiple_labels}</p>
      <div className="row">
        <label>Version name <input value={name} maxLength={160} onChange={(event) => setName(event.target.value)} /></label>
        <button className="btn" type="button" disabled={upload.isPending || !name.trim()}
          onClick={() => upload.mutate(false)}>Save version</button>
      </div>
    </div>}
    {upload.isSuccess && "id" in upload.data && <p role="status">Saved {upload.data.name}.</p>}
    {(upload.error || activation.error || versions.error) && <p className="error" role="alert">
      {(upload.error || activation.error || versions.error)?.message}
    </p>}
    {versions.data?.versions.length ? <ul>
      {versions.data.versions.map((version) => <li key={version.id}>
        {version.name} · {version.with_university} with university{" "}
        {versions.data.active_id === version.id ? <strong>Active</strong> :
          <button className="btn" type="button" disabled={activation.isPending}
            onClick={() => activation.mutate(version.id)}>Activate</button>}
      </li>)}
    </ul> : <p className="muted">{versions.isLoading ? "Loading roster versions…" : "No saved roster versions."}</p>}
  </>;
}
