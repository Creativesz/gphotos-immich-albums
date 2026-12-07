import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, Status, whenSignedOut } from "./api";
import { Albums } from "./Albums";
import { SettingsPage } from "./Settings";
import { StatusPage } from "./StatusPage";
import "./style.css";

const PAGES = ["status", "albums", "settings"] as const;
type Page = (typeof PAGES)[number];
const pageFromHash = (): Page => PAGES.find((p) => "#" + p === location.hash) ?? "status";

function Login({ done }: { done: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <form
      className="card login"
      onSubmit={(event) => {
        event.preventDefault();
        api("/login", "POST", { password }).then(done, (e: Error) => setError(e.message));
      }}
    >
      <h1>gphotos-immich-albums</h1>
      <label>
        Password
        <input type="password" autoComplete="current-password" autoFocus required value={password}
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <button className="primary">Sign in</button>
      <p role="alert" className="bad">{error}</p>
    </form>
  );
}

function App() {
  const [signedIn, setSignedIn] = useState<boolean>();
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
    whenSignedOut(() => setSignedIn(false));
    const onHash = () => setPage(pageFromHash());
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    if (signedIn === false) return;
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [signedIn, refresh]);

  if (signedIn === false) return <Login done={() => setSignedIn(true)} />;
  if (!status) return <p className="card">{offline ? "Cannot reach the server." : "Loading…"}</p>;

  return (
    <>
      <header>
        <h1>gphotos-immich-albums</h1>
        <nav>
          {PAGES.map((p) => (
            <a key={p} href={"#" + p} aria-current={p === page ? "page" : undefined}>
              {p[0].toUpperCase() + p.slice(1)}
            </a>
          ))}
          <button className="link" onClick={() => api("/logout", "POST").then(() => setSignedIn(false))}>
            Sign out
          </button>
        </nav>
      </header>
      <main>
        {offline && <p role="alert" className="card bad">Cannot reach the server.</p>}
        {!status.configured && page !== "settings" && (
          <p className="card">Almost there: fill in Immich and upload your cookies on the <a href="#settings">Settings</a> page.</p>
        )}
        {page === "status" && <StatusPage status={status} refresh={refresh} />}
        {page === "albums" && <Albums running={status.running} />}
        {page === "settings" && <SettingsPage />}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
