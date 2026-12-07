import { useEffect, useState } from "react";
import { Album, api, Status } from "./api";

const when = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const count = (n: number) => n.toLocaleString();

export function StatusPage({ status, refresh }: { status: Status; refresh: () => void }) {
  const [error, setError] = useState("");
  const [albums, setAlbums] = useState<Album[]>([]);
  const { last_run: last, running } = status;
  useEffect(() => { api<Album[]>("/albums").then(setAlbums, () => {}); }, [running]);

  const start = (kind: "sync" | "preview") => {
    setError("");
    api("/run", "POST", { kind }).then(refresh, (e: Error) => setError(e.message));
  };
  const [tone, headline] = running
    ? ["busy", running === "preview" ? "Making a preview…" : "Synchronising…"]
    : !last ? ["busy", "Not run yet"] : last.ok ? ["good", "Working"] : ["bad", "Not working"];
  const synced = albums.filter((a) => a.enabled);
  const found = synced.reduce((total, a) => total + (a.found ?? 0), 0);

  return (
    <>
      <section className={`panel hero ${tone}`}>
        <h2 role="status">{headline}</h2>
        {last && !last.ok && (
          <p className="bad">
            {last.error} {last.signed_out && <a href="#settings">Upload new cookies</a>}
          </p>
        )}
        <div className="route">
          <div>
            <strong>{count(synced.length)}</strong>
            <span>albums from Google Photos</span>
          </div>
          <div className={running ? "line moving" : "line"} aria-hidden="true" />
          <div>
            <strong>{count(found)}</strong>
            <span>album photos matched in Immich</span>
          </div>
        </div>
        <div className="foot">
          <p className="muted">
            Last run: {last ? when(last.time) : "never"}
            <br />
            Next run: {status.next_run && status.configured ? when(status.next_run) : "not planned"}
          </p>
          <div className="row">
            <button disabled={!status.configured || !!running} onClick={() => start("preview")}
              title="Shows what a run would do, without changing anything">
              Preview
            </button>
            <button className="primary" disabled={!status.configured || !!running} onClick={() => start("sync")}>
              Sync now
            </button>
          </div>
        </div>
        <p role="alert" className="bad">{error}</p>
      </section>
      <section className="panel">
        <h2>Recent messages</h2>
        {status.messages.length === 0 && <p className="muted">Nothing since the last restart.</p>}
        <ul className="messages">
          {status.messages.map((m, i) => (
            <li key={i} className={m.level === "INFO" ? "" : "bad"}>
              <time>{new Date(m.time * 1000).toLocaleTimeString()}</time>
              <span>{m.text}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
