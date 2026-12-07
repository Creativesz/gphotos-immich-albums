import { useState } from "react";
import { api, Status } from "./api";

const when = (seconds: number) => new Date(seconds * 1000).toLocaleString();

export function StatusPage({ status, refresh }: { status: Status; refresh: () => void }) {
  const [error, setError] = useState("");
  const { last_run: last, running } = status;
  const start = (kind: "sync" | "preview") => {
    setError("");
    api("/run", "POST", { kind }).then(refresh, (e: Error) => setError(e.message));
  };
  const [tone, headline] = running
    ? ["busy", running === "preview" ? "Making a preview…" : "Synchronising…"]
    : !last ? ["busy", "Not run yet"] : last.ok ? ["good", "Working"] : ["bad", "Not working"];

  return (
    <>
      <section className="card">
        <h2 className={tone} role="status">● {headline}</h2>
        {last && !last.ok && (
          <p className="bad">
            {last.error} {last.signed_out && <a href="#settings">Upload new cookies</a>}
          </p>
        )}
        <p>
          Last run: {last ? when(last.time) : "never"}
          <br />
          Next run: {status.next_run && status.configured ? when(status.next_run) : "—"}
        </p>
        <div className="row">
          <button className="primary" disabled={!status.configured || !!running} onClick={() => start("sync")}>
            Sync now
          </button>
          <button disabled={!status.configured || !!running} onClick={() => start("preview")}>
            Preview (changes nothing)
          </button>
        </div>
        <p role="alert" className="bad">{error}</p>
      </section>
      <section className="card">
        <h2>Recent messages</h2>
        {status.messages.length === 0 && <p className="muted">Nothing since the last restart.</p>}
        <ul className="messages">
          {status.messages.map((m, i) => (
            <li key={i} className={m.level === "INFO" ? "" : "bad"}>
              <time>{new Date(m.time * 1000).toLocaleTimeString()}</time> {m.text}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
