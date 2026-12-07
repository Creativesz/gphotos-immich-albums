import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, Status, whenSignedOut } from "./api";
import { Albums } from "./Albums";
import { Brand, NAME } from "./Brand";
import { Dashboard } from "./Dashboard";
import { Setup } from "./Setup";
import { SettingsPage } from "./Settings";
import { StatusPage } from "./StatusPage";
import { ThemeButton } from "./Theme";
import "./style.css";

const PAGES = ["status", "dashboard", "albums", "settings"] as const;
type Page = (typeof PAGES)[number];
const label = (p: Page) => p[0].toUpperCase() + p.slice(1);
const pageFromHash = (): Page => PAGES.find((p) => "#" + p === location.hash) ?? "status";

function Login({ done }: { done: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <form
      className="panel login"
      onSubmit={(event) => {
        event.preventDefault();
        api("/login", "POST", { username, password }).then(done, (e: Error) => setError(e.message));
      }}
    >
      <ThemeButton className="theme-corner" />
      <h1><Brand /></h1>
      <label>
        User name
        <input autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
      </label>
      <label>
        Password
        <input type="password" autoComplete="current-password" required value={password}
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <button className="primary">Sign in</button>
      <p role="alert" className="bad">{error}</p>
    </form>
  );
}

function App() {
  const [signedIn, setSignedIn] = useState<boolean>();
  const [needsSetup, setNeedsSetup] = useState(false);
  const [status, setStatus] = useState<Status>();
  const [offline, setOffline] = useState(false);
  const [page, setPage] = useState<Page>(pageFromHash);

  const refresh = useCallback(() => {
    api<Status>("/status").then(
      (s) => { setStatus(s); setSignedIn(true); setOffline(false); },
      () => setOffline(true),
    );
  }, []);

  useEffect(() => {
    document.title = signedIn ? `${label(page)} | ${NAME}` : NAME;
  }, [page, signedIn]);

  useEffect(() => {
    whenSignedOut(() => setSignedIn(false));
    const onHash = () => setPage(pageFromHash());
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api<{ needs_setup: boolean; signed_in: boolean }>("/session").then(
      (s) => { setNeedsSetup(s.needs_setup); setSignedIn(s.signed_in); },
      () => setOffline(true),
    );
  }, []);

  useEffect(() => {
    if (!signedIn) return;
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [signedIn, refresh]);

  if (needsSetup || status?.setup_pending) {
    if (!needsSetup && signedIn === false) return <Login done={() => setSignedIn(true)} />;
    return (
      <Setup needsAccount={needsSetup} accountCreated={() => setSignedIn(true)}
        done={() => { setNeedsSetup(false); setStatus(undefined); location.hash = "status"; refresh(); }} />
    );
  }
  if (signedIn === false) return <Login done={() => setSignedIn(true)} />;
  if (!status) return <p className="panel">{offline ? "Cannot reach the server." : "Loading…"}</p>;

  return (
    <>
      <header className="top">
        <div className="wrap">
          <div className="bar">
            <Brand />
            <div className="row">
              <ThemeButton />
              <button onClick={() => api("/logout", "POST").then(() => setSignedIn(false))}>Sign out</button>
            </div>
          </div>
          <nav>
            {PAGES.map((p) => (
              <a key={p} href={"#" + p} aria-current={p === page ? "page" : undefined}>{label(p)}</a>
            ))}
          </nav>
        </div>
      </header>
      <main>
        {offline && <p role="alert" className="panel bad">Cannot reach the server.</p>}
        {!status.configured && page !== "settings" && (
          <p className="panel">Almost there: fill in Immich and upload your cookies on the <a href="#settings">Settings</a> page.</p>
        )}
        {page === "status" && <StatusPage status={status} refresh={refresh} />}
        {page === "dashboard" && <Dashboard running={status.running} session={status.session} />}
        {page === "albums" && <Albums running={status.running} />}
        {page === "settings" && <SettingsPage />}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
