import Brand from "../components/Brand";
import ThemeSwitch from "../components/ThemeSwitch";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";

export default function LoginPage() {
  const { pathname, search, hash } = window.location;
  const denied = new URLSearchParams(search).get("error") === "no_access";
  const openingReport = pathname === "/reports" || (pathname === "/analytics" && hash === "#report");
  const login = useQuery({
    queryKey: ["login-method"], queryFn: () => api.get<{ method: "local" | "yandex" }>("/api/auth/method"),
  });
  return (
    <main className="login-page">
      <section className="login-hero">
        <div className="brand"><Brand size={32} />Fedlab Grader</div>
        <div><h1>Fair, fast grading of team work</h1>
          <p>AI-assisted checking of case presentations with full transparency: every step, every score and every cost in one place.</p></div>
        <div className="small" style={{ opacity: 0.8 }}>Business solutions laboratory · autumn 2026</div>
        <span className="blob" style={{ width: 420, height: 420, right: -140, top: -120 }} />
        <span className="blob" style={{ width: 260, height: 260, right: 120, bottom: -110 }} />
      </section>
      <section className="login-form">
        <ThemeSwitch />
        <div className="login-card">
          <h2 style={{ marginTop: 0, fontSize: "1.6rem" }}>Sign in</h2>
          {login.isPending && <p className="muted">Checking sign-in options…</p>}
          {login.isError && <p className="error" role="alert">Cannot load sign-in options. Reload this page to try again.</p>}
          {login.data?.method === "local" && <form method="get" action="/api/auth/dev-login">
            <p className="muted">Sign in to this local Fedlab instance with your local account email.</p>
            <label htmlFor="local-login-email">Email</label>
            <input id="local-login-email" name="email" type="email" autoComplete="email" required
              style={{ display: "block", width: "100%", margin: ".4rem 0 1rem" }} />
            <input type="hidden" name="return_to" value={openingReport ? "/reports" : "/"} />
            <button className="btn primary big">Sign in locally</button>
          </form>}
          {login.data?.method === "yandex" && <>
            <p className="muted">Use your Yandex ID. Access is granted by an administrator.</p>
            {denied && <p className="error">This Yandex account has no access. Ask an admin to add your e-mail.</p>}
            <a className="btn primary big" href="/api/auth/login">Sign in with Yandex ID</a>
            <p className="small muted" style={{ marginBottom: 0 }}>No access yet? Ask an admin to add your e-mail.</p>
          </>}
        </div>
      </section>
    </main>
  );
}
