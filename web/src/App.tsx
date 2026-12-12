import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "./api";
import type { Me } from "./types";
import Layout from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import RunsPage from "./pages/RunsPage";
import RunPage from "./pages/RunPage";
import TeamPage from "./pages/TeamPage";
import UsersPage from "./pages/UsersPage";
import PromptsPage from "./pages/PromptsPage";
import ModelsPage from "./pages/ModelsPage";
import SettingsPage, { CacheDangerZone } from "./pages/SettingsPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import PlaygroundPage from "./pages/PlaygroundPage";
import ApiPage from "./pages/ApiPage";
import ManualPage from "./pages/ManualPage";
import IntegrationsPage from "./pages/IntegrationsPage";

// useQuery(key, fn): "fetch this data, cache it under this key, tell me loading/error/data".
// Here it answers the question "who am I?"; a 401 means "not logged in" and shows the login page.
export function useMe() {
  return useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try { return await api.get<Me>("/api/auth/me"); }
      catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; }
    },
  });
}

export default function App() {
  const me = useMe();
  const { search } = useLocation();
  if (me.isLoading) return <p className="center muted">Loading…</p>;
  if (me.isError) return <p className="center error">Cannot reach the server: {String(me.error)}</p>;
  if (!me.data) return <LoginPage />;

  const admin = me.data.role === "admin";
  const legacySections = [
    ["/developers", "/integrations", "#api"],
    ["/models", "/settings", "#models"],
    ["/prompts", "/settings", "#prompts"],
    ["/users", "/settings", "#users"],
  ];

  // <Routes> shows exactly one page depending on the URL. ":runId" is a URL parameter that the
  // page reads with useParams().
  return (
    <Layout me={me.data}>
      <Routes>
        <Route path="/" element={<RunsPage me={me.data} />} />
        <Route path="/runs/:runId" element={<RunPage me={me.data} />} />
        <Route path="/runs/:runId/teams/:teamId" element={<TeamPage />} />
        <Route path="/analytics" element={<AnalyticsPage admin={admin} />} />
        <Route path="/reports" element={<Navigate to={{ pathname: "/analytics", search, hash: "#report" }} replace />} />
        <Route path="/playground" element={<PlaygroundPage />} />
        <Route path="/integrations" element={admin ? <>
          <section className="page-section" id="api"><ApiPage /></section>
          <section className="page-section"><IntegrationsPage /></section>
        </> : <Navigate to="/" replace />} />
        <Route path="/manual" element={<ManualPage me={me.data} />} />
        <Route path="/settings" element={admin ? <>
          <section className="page-section"><SettingsPage /></section>
          <section className="page-section" id="models"><ModelsPage me={me.data} /></section>
          <section className="page-section" id="prompts"><PromptsPage me={me.data} /></section>
          <section className="page-section" id="users"><UsersPage /></section>
          <section className="page-section"><CacheDangerZone /></section>
        </> : <Navigate to="/" replace />} />
        {legacySections.map(([path, pathname, hash]) => (
          <Route key={path} path={path} element={<Navigate to={admin ? { pathname, search, hash } : "/"} replace />} />
        ))}
        <Route path="*" element={<Navigate to="/" />} />
      </Routes>
    </Layout>
  );
}
