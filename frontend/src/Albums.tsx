import { useEffect, useState } from "react";
import { Album, api } from "./api";

const byName = (a: Album, b: Album) => a.title.localeCompare(b.title);
/** Share of files found; null for skipped or unchecked albums, which sort last. */
const ratio = (a: Album) => (a.enabled && a.total ? (a.found ?? 0) / a.total : null);
const byRatio = (direction: 1 | -1) => (a: Album, b: Album) => {
  const x = ratio(a), y = ratio(b);
  if (x === null || y === null) return Number(x === null) - Number(y === null) || byName(a, b);
  return (x - y) * direction || byName(a, b);
};
const SORTS = {
  name: { label: "Name (A to Z)", order: byName },
  "name-desc": { label: "Name (Z to A)", order: (a: Album, b: Album) => byName(b, a) },
  selected: { label: "Selected first", order: (a: Album, b: Album) => Number(b.enabled) - Number(a.enabled) || byName(a, b) },
  unselected: { label: "Skipped first", order: (a: Album, b: Album) => Number(a.enabled) - Number(b.enabled) || byName(a, b) },
  "ratio-low": { label: "Found: lowest share first", order: byRatio(1) },
  "ratio-high": { label: "Found: highest share first", order: byRatio(-1) },
};

export function Albums({ running }: { running: string | null }) {
  const [albums, setAlbums] = useState<Album[]>();
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<keyof typeof SORTS>("name");
  const [error, setError] = useState("");

  const load = () => api<Album[]>("/albums").then(setAlbums, (e: Error) => setError(e.message));
  useEffect(() => { load(); }, [running]);

  if (!albums) return <p className="panel">{error || "Loading…"}</p>;
  if (!albums.length) return <p className="panel">No albums yet. They appear after the first run.</p>;

  const shown = albums
    .filter((a) => a.title.toLowerCase().includes(search.toLowerCase()))
    .sort(SORTS[sort].order);

  const set = (keys: string[], enabled: boolean) => {
    setError("");
    setAlbums(albums.map((a) => (keys.includes(a.key) ? { ...a, enabled } : a)));
    api("/albums", "PUT", { keys, enabled }).catch((e: Error) => { setError(e.message); load(); });
  };

  return (
    <section className="panel">
      <h2>Albums ({albums.filter((a) => a.enabled).length} of {albums.length} synchronised)</h2>
      <div className="filters">
        <label>
          Search
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label>
          Sort by
          <select value={sort} onChange={(e) => setSort(e.target.value as keyof typeof SORTS)}>
            {Object.entries(SORTS).map(([key, s]) => <option key={key} value={key}>{s.label}</option>)}
          </select>
        </label>
      </div>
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
