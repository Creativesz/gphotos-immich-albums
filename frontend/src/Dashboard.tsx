import { useEffect, useState } from "react";
import { api, RunRecord, Status } from "./api";

const DAYS = 30;

type Day = { label: string; added: number; albums: number; failed: number; duration: number; runs: number };

/** The last DAYS calendar days in the browser's time zone, oldest first. */
function perDay(runs: RunRecord[]): Day[] {
  return Array.from({ length: DAYS }, (_, i) => {
    const date = new Date();
    date.setDate(date.getDate() - (DAYS - 1 - i));
    const own = runs.filter((r) => new Date(r.time * 1000).toDateString() === date.toDateString());
    const sum = (value: (r: RunRecord) => number) => own.reduce((total, r) => total + value(r), 0);
    return {
      label: date.toLocaleDateString(undefined, { day: "numeric", month: "short" }),
      added: sum((r) => r.added),
      albums: sum((r) => r.created + r.renamed),
      failed: sum((r) => (r.ok ? 0 : 1)),
      duration: own.length ? Math.round(sum((r) => r.duration) / own.length) : 0,
      runs: own.length,
    };
  });
}

function Chart({ title, days, value, unit = "", tone = "series" }: {
  title: string; days: Day[]; value: (d: Day) => number; unit?: string; tone?: "series" | "critical";
}) {
  const [picked, setPicked] = useState<Day>();
  const max = Math.max(1, ...days.map(value));
  const total = days.reduce((t, d) => t + value(d), 0);
  return (
    <section className="panel">
      <h2>{title}</h2>
      <p className="muted readout">
        {picked ? `${picked.label}: ${value(picked)}${unit}` : total ? `Highest day: ${max}${unit}` : "Nothing in the last 30 days"}
      </p>
      <div className={"chart " + tone} role="img" aria-label={`${title}, last ${DAYS} days. The table below has the numbers.`}
        onMouseLeave={() => setPicked(undefined)}>
        {days.map((d) => (
          <div key={d.label} onMouseEnter={() => setPicked(d)} onClick={() => setPicked(d)}>
            {value(d) > 0 && <span style={{ height: `${(value(d) / max) * 100}%` }} />}
          </div>
        ))}
      </div>
      <div className="axis muted"><span>{days[0].label}</span><span>today</span></div>
    </section>
  );
}

/** 90 -> "1 min", 7200 -> "2 h", 200000 -> "2 days" */
function age(seconds: number) {
  if (seconds < 3600) return `${Math.max(0, Math.floor(seconds / 60))} min`;
  if (seconds < 172800) return `${Math.floor(seconds / 3600)} h`;
  return `${Math.floor(seconds / 86400)} days`;
}

/** How long the uploaded cookies have lasted, and whether keeping them alive works. */
function GoogleSession({ session: { uploaded, refresh, signed_out_since: ended } }: { session: Status["session"] }) {
  const when = (t: number) => new Date(t * 1000).toLocaleString();
  const dead = ended !== null && (uploaded === null || ended >= uploaded);
  return (
    <section className="panel">
      <h2>Google session</h2>
      <p className={dead ? "bad" : ""}>
        {dead
          ? uploaded === null
            ? `The cookies stopped working on ${when(ended)}.`
            : `The cookies stopped working about ${age(ended - uploaded)} after the upload.`
          : uploaded === null
            ? "Age of the cookies unknown. It is shown after the next upload."
            : `Cookies uploaded ${age(Date.now() / 1000 - uploaded)} ago (${when(uploaded)}).`}
      </p>
      {!dead && refresh && (
        <p className={refresh.ok ? "muted" : "busy"}>
          {refresh.ok ? "Google accepted the last session check, " : "Google refused the last session check, "}
          {when(refresh.time)}.{" "}
          {refresh.renewed ? `Last new session cookie: ${when(refresh.renewed)}.` : "No new session cookie received yet."}
        </p>
      )}
    </section>
  );
}

export function Dashboard({ running, session }: { running: string | null; session: Status["session"] }) {
  const [runs, setRuns] = useState<RunRecord[]>();
  const [error, setError] = useState("");
  useEffect(() => { api<RunRecord[]>("/history").then(setRuns, (e: Error) => setError(e.message)); }, [running]);

  if (!runs) return <p className="panel">{error || "Loading…"}</p>;
  if (!runs.length) {
    return (
      <>
        <p className="panel">No runs recorded yet. The dashboard fills from the next run.</p>
        <GoogleSession session={session} />
      </>
    );
  }

  const days = perDay(runs);
  const week = days.slice(-7);
  const weekRuns = week.reduce((t, d) => t + d.runs, 0);
  const tiles: [string, string | number][] = [
    ["Photos added today", days[DAYS - 1].added],
    ["Photos added, 30 days", days.reduce((t, d) => t + d.added, 0)],
    ["Failed runs, 7 days", week.reduce((t, d) => t + d.failed, 0)],
    ["Average run, 7 days", weekRuns ? `${Math.round(week.reduce((t, d) => t + d.duration * d.runs, 0) / weekRuns)} s` : "—"],
  ];

  return (
    <>
      <dl className="tiles">
        {tiles.map(([label, number]) => (
          <div key={label}><dt className="muted">{label}</dt><dd>{number}</dd></div>
        ))}
      </dl>
      <GoogleSession session={session} />
      <Chart title="Photos added per day" days={days} value={(d) => d.added} />
      <Chart title="Albums created or renamed per day" days={days} value={(d) => d.albums} />
      <Chart title="Failed runs per day" days={days} value={(d) => d.failed} tone="critical" />
      <Chart title="Average run duration per day" days={days} value={(d) => d.duration} unit=" s" />
      <section className="panel">
        <h2>Latest runs</h2>
        <div className="scroll">
          <table>
            <thead><tr><th>Time</th><th>Result</th><th>Duration</th><th>Albums checked</th><th>Added</th><th>Failed albums</th></tr></thead>
            <tbody>
              {runs.slice(-20).reverse().map((r) => (
                <tr key={r.time}>
                  <td>{new Date(r.time * 1000).toLocaleString()}</td>
                  <td className={r.ok ? "good" : "bad"} title={r.error ?? ""}>{r.ok ? "✓ OK" : "✗ Failed"}</td>
                  <td>{r.duration} s</td><td>{r.checked}</td><td>{r.added}</td><td>{r.failed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <details>
          <summary>Numbers per day</summary>
          <div className="scroll">
            <table>
              <thead><tr><th>Day</th><th>Runs</th><th>Added</th><th>Albums</th><th>Failed</th><th>Average</th></tr></thead>
              <tbody>
                {days.filter((d) => d.runs).reverse().map((d) => (
                  <tr key={d.label}><td>{d.label}</td><td>{d.runs}</td><td>{d.added}</td><td>{d.albums}</td><td>{d.failed}</td><td>{d.duration} s</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
    </>
  );
}
