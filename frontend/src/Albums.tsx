import { useEffect, useState } from "react";
import { Album, api } from "./api";

export function Albums({ running }: { running: string | null }) {
  const [albums, setAlbums] = useState<Album[]>();
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  const load = () => api<Album[]>("/albums").then(setAlbums, (e: Error) => setError(e.message));
  useEffect(() => { load(); }, [running]);

  if (!albums) return <p className="panel">{error || "Loading…"}</p>;
  if (!albums.length) return <p className="panel">No albums yet. They appear after the first run.</p>;

  const shown = albums
    .filter((a) => a.title.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => a.title.localeCompare(b.title));

  const set = (keys: string[], enabled: boolean) => {
    setError("");
    setAlbums(albums.map((a) => (keys.includes(a.key) ? { ...a, enabled } : a)));
    api("/albums", "PUT", { keys, enabled }).catch((e: Error) => { setError(e.message); load(); });
  };

  return (
    <section className="panel">
      <h2>Albums ({albums.filter((a) => a.enabled).length} of {albums.length} synchronised)</h2>
      <label>
        Search
        <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>
      <div className="row">
        <button onClick={() => set(shown.map((a) => a.key), true)}>Turn on all shown</button>
        <button onClick={() => set(shown.map((a) => a.key), false)}>Turn off all shown</button>
      </div>
      <p className="muted">Changes apply at the next run. “Found” is how many files are already in Immich.</p>
      <p role="alert" className="bad">{error}</p>
      <ul className="albums">
        {shown.map((a) => (
          <li key={a.key}>
            <label className="check">
              <input type="checkbox" checked={a.enabled} onChange={(e) => set([a.key], e.target.checked)} />
              <span>{a.title}</span>
            </label>
            <span className={a.error ? "bad" : "muted"}>
              {a.error ?? (!a.enabled ? "skipped" : a.found == null ? "not checked yet" : `${a.found} of ${a.total} found`)}
            </span>
            {a.enabled && !!a.total && <meter min={0} max={a.total} value={a.found ?? 0} aria-hidden="true" />}
          </li>
        ))}
      </ul>
    </section>
  );
}
