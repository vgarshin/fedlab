import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

type University = { alias: string; university: string; office: string };
type Office = { office: string; city: string; region: string; district: string };
type Glossary = { universities: University[]; offices: Office[] };
type Version = { id: string; name: string };
type Versions = { active_id: string | null; versions: Version[] };

const endpoint = "/api/settings/report-glossaries";
const versionQuery = ["report-glossaries"];
const pageSize = 20;
const universityColumns: [keyof University, string][] = [
  ["alias", "Source university name"], ["university", "Canonical university name"], ["office", "VTB office code"],
];
const officeColumns: [keyof Office, string][] = [
  ["office", "VTB office code"], ["city", "City"], ["region", "Region"], ["district", "Federal district"],
];

function GlossaryTable<T extends Record<string, string>>({ rows, columns, blank, onChange }: {
  rows: T[]; columns: [Extract<keyof T, string>, string][]; blank: T; onChange: (rows: T[]) => void;
}) {
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(0);
  const needle = filter.trim().toLocaleLowerCase();
  const matches = rows.map((row, index) => ({ row, index })).filter(({ row }) =>
    Object.values(row).some(value => value.toLocaleLowerCase().includes(needle)),
  );
  const currentPage = Math.min(page, Math.max(0, Math.ceil(matches.length / pageSize) - 1));
  const start = currentPage * pageSize;
  const end = Math.min(start + pageSize, matches.length);
  return <>
    <div className="row">
      <label>Filter rows <input type="search" value={filter} onChange={event => {
        setFilter(event.currentTarget.value);
        setPage(0);
      }} /></label>
      <button className="btn" onClick={() => {
        onChange([...rows, { ...blank }]);
        setFilter("");
        setPage(Math.floor(rows.length / pageSize));
      }}>Add row</button>
    </div>
    <div className="tscroll"><table className="report-glossary-table">
      <thead><tr>{columns.map(([key, title]) => <th scope="col" key={key}>{title}</th>)}<th scope="col">Actions</th></tr></thead>
      <tbody>{matches.slice(start, end).map(({ row, index }) => <tr key={index}>
        {columns.map(([key, title]) => <td key={key}><input type="text" aria-label={`${title}, row ${index + 1}`}
          value={row[key]} onChange={event => {
            const nextValue = event.currentTarget.value;
            onChange(rows.map((item, i) => i === index ? { ...item, [key]: nextValue } : item));
          }} /></td>)}
        <td><button className="btn sm" aria-label={`Remove row ${index + 1}`}
          onClick={() => onChange(rows.filter((_, i) => i !== index))}>Remove</button></td>
      </tr>)}
      {!matches.length && <tr><td colSpan={columns.length + 1} className="muted">No matching rows.</td></tr>}
      </tbody>
    </table></div>
    <div className="row">
      <button className="btn sm" disabled={start === 0} onClick={() => setPage(currentPage - 1)}>Previous</button>
      <span className="small muted">{matches.length ? `${start + 1}–${end} of ${matches.length}` : "0 rows"}</span>
      <button className="btn sm" disabled={end >= matches.length} onClick={() => setPage(currentPage + 1)}>Next</button>
    </div>
  </>;
}

export default function ReportSettings() {
  const qc = useQueryClient();
  const report = useQuery({ queryKey: versionQuery, queryFn: () => api.get<Versions>(endpoint) });
  const [selection, setSelection] = useState("");
  const [draft, setDraft] = useState<Glossary>();
  const [workbook, setWorkbook] = useState<File>();
  const [name, setName] = useState("");
  const [section, setSection] = useState<"universities" | "offices">("universities");
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState("");
  const selected = selection || report.data?.active_id || report.data?.versions[0]?.id || "";
  const active = report.data?.versions.find(version => version.id === report.data?.active_id);

  function edit(glossary: Glossary, label = "") {
    setDraft(glossary);
    setName(label);
    setSection("universities");
    setRevision(value => value + 1);
    setMessage("");
  }

  const openVersion = useMutation({
    mutationFn: (id: string) => api.get<Version & { glossary: Glossary }>(`${endpoint}/${id}`),
    onSuccess: value => edit(value.glossary, value.name),
  });
  const preview = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.set("file", file);
      return api.upload<Glossary>(`${endpoint}/workbook-preview`, body);
    },
    onSuccess: value => edit(value),
  });
  const save = useMutation({
    mutationFn: (body: { name: string; glossary: Glossary }) => api.post<Version>(endpoint, body),
    onSuccess: async version => {
      setSelection(version.id);
      setMessage(`Saved “${version.name}”. Activate this version to use it in new reports.`);
      await qc.invalidateQueries({ queryKey: versionQuery });
    },
  });
  const activate = useMutation({
    mutationFn: (id: string) => api.put<{ active_id: string }>(`${endpoint}/${id}/activate`, {}),
    onSuccess: async () => {
      setMessage("Glossary activated. Existing reports retain their original version.");
      await qc.invalidateQueries({ queryKey: versionQuery });
    },
  });
  const busy = openVersion.isPending || preview.isPending || save.isPending || activate.isPending;
  const error = openVersion.error || preview.error || save.error || activate.error;

  function resetResults() {
    openVersion.reset();
    preview.reset();
    save.reset();
    activate.reset();
    setMessage("");
  }

  return <section className="card" aria-labelledby="report-settings-heading">
    <h3 id="report-settings-heading">Report settings</h3>
    <p className="muted small">Manage university aliases and VTB office geography. New reports use the active version.</p>
    <p>Active glossary: <strong>{active?.name ?? (report.isLoading ? "Loading…" : "None")}</strong></p>
    {report.isError && <p className="error" role="alert">Could not load glossary versions.</p>}
    <div className="row">
      <label htmlFor="report-glossary-version">Version</label>
      <select id="report-glossary-version" value={selected} disabled={busy || report.isLoading} onChange={event => {
        setSelection(event.currentTarget.value);
        resetResults();
      }}>
        {!report.data?.versions.length && <option value="">No saved versions</option>}
        {report.data?.versions.map(version => <option value={version.id} key={version.id}>
          {version.name} · {version.id.slice(0, 8)}{version.id === report.data?.active_id ? " (active)" : ""}
        </option>)}
      </select>
      <button className="btn" disabled={busy || !selected} onClick={() => { resetResults(); openVersion.mutate(selected); }}>Open for editing</button>
      <button className="btn" disabled={busy || !selected || selected === report.data?.active_id}
        onClick={() => { resetResults(); activate.mutate(selected); }}>Activate selected version</button>
    </div>
    <div className="row" style={{ marginTop: ".8rem" }}>
      <label htmlFor="report-glossary-workbook">Glossary workbook (XLSX)</label>
      <input id="report-glossary-workbook" type="file" accept=".xlsx" disabled={busy}
        onChange={event => { setWorkbook(event.currentTarget.files?.[0]); resetResults(); }} />
      <button className="btn" disabled={busy || !workbook} onClick={() => {
        if (workbook) { resetResults(); preview.mutate(workbook); }
      }}>{preview.isPending ? "Reading workbook…" : "Preview workbook"}</button>
      <button className="btn" disabled={busy} onClick={() => {
        resetResults();
        edit({ universities: [], offices: [] });
      }}>Start empty</button>
    </div>
    <p className="muted small">The preview reads only the reference sheets data_roo and РОО_Город. Check the proposed office regions before activation.</p>
    {draft && <fieldset disabled={busy} style={{ border: 0, padding: 0, minWidth: 0 }}>
      <div className="row">
        <button className="btn" aria-pressed={section === "universities"} onClick={() => setSection("universities")}>
          Universities ({draft.universities.length})
        </button>
        <button className="btn" aria-pressed={section === "offices"} onClick={() => setSection("offices")}>
          Offices and regions ({draft.offices.length})
        </button>
        <span className="muted small">{draft.offices.filter(office => !office.region.trim()).length} offices without a region</span>
      </div>
      {section === "universities" ? <GlossaryTable key={`university-${revision}`} rows={draft.universities} columns={universityColumns}
        blank={{ alias: "", university: "", office: "" }} onChange={universities => {
          setDraft({ ...draft, universities }); resetResults();
        }} /> :
        <GlossaryTable key={`office-${revision}`} rows={draft.offices} columns={officeColumns}
          blank={{ office: "", city: "", region: "", district: "" }} onChange={offices => {
            setDraft({ ...draft, offices }); resetResults();
          }} />}
      <div className="row" style={{ marginTop: ".8rem" }}>
        <label htmlFor="report-glossary-name">Version name</label>
        <input id="report-glossary-name" value={name} maxLength={160} onChange={event => setName(event.currentTarget.value)} />
        <button className="btn primary" disabled={!name.trim() || !(draft.universities.length || draft.offices.length)}
          onClick={() => { resetResults(); save.mutate({ name: name.trim(), glossary: draft }); }}>Save new version</button>
      </div>
    </fieldset>}
    {error && <p className="error" role="alert">{error.message}</p>}
    {message && <p className="muted" role="status">{message}</p>}
  </section>;
}
