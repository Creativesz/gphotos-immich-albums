import { FormEvent, ReactNode, useEffect, useState } from "react";
import { api, MailOptions, Settings, Smtp } from "./api";

type Result = { ok: boolean; text: string };

function Section({ title, result, onSubmit, children }: {
  title: string; result?: Result; onSubmit?: (e: FormEvent) => void; children: ReactNode;
}) {
  return (
    <form className="panel section" onSubmit={(e) => { e.preventDefault(); onSubmit?.(e); }}>
      <h2>{title}</h2>
      <div>
        {children}
        <p role="status" className={result?.ok === false ? "bad" : "good"}>{result?.text}</p>
      </div>
    </form>
  );
}

function useAction() {
  const [result, setResult] = useState<Result>();
  const act = (done: string, request: () => Promise<unknown>) => {
    setResult({ ok: true, text: "Working…" });
    request().then(
      () => setResult({ ok: true, text: done }),
      (e: Error) => setResult({ ok: false, text: e.message }),
    );
  };
  return [result, act] as const;
}

export function SettingsPage() {
  const [settings, setSettings] = useState<Settings>();
  const [error, setError] = useState("");
  const load = () => api<Settings>("/settings").then(setSettings, (e: Error) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!settings) return <p className="panel">{error || "Loading…"}</p>;
  return (
    <>
      <ImmichForm settings={settings} reload={load} />
      <CookiesForm settings={settings} reload={load} />
      <ScheduleForm settings={settings} reload={load} />
      <MailForm settings={settings} reload={load} />
      <AccountForm settings={settings} reload={load} />
    </>
  );
}

type Props = { settings: Settings; reload: () => Promise<unknown> };

export function ImmichForm({ settings, reload }: Props) {
  const [url, setUrl] = useState(settings.immich_url);
  const [key, setKey] = useState("");
  const [result, act] = useAction();
  const body = { url, api_key: key };
  return (
    <Section title="Immich" result={result}
      onSubmit={() => act("Saved.", () => api("/settings/immich", "PUT", body).then(() => { setKey(""); return reload(); }))}>
      <label>
        Address
        <input type="url" required placeholder="http://127.0.0.1:2283" value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      <label>
        API key
        <input type="password" autoComplete="off" placeholder={settings.has_api_key ? "saved — leave empty to keep" : ""}
          value={key} onChange={(e) => setKey(e.target.value)} />
      </label>
      <p className="muted">Needs asset.upload, album.read, album.create and albumAsset.create; album.update to follow renames.</p>
      <div className="row">
        <button className="primary">Save</button>
        <button type="button" onClick={() => act("Connection works.", () => api("/settings/immich/test", "POST", body))}>
          Test connection
        </button>
      </div>
    </Section>
  );
}

export function CookiesForm({ settings, reload }: Props) {
  const [result, act] = useAction();
  return (
    <Section title="Google Photos cookies" result={result}>
      <p>{settings.has_cookies ? "Cookies are saved." : "No cookies yet."}</p>
      <ol className="muted">
        <li>In Firefox, open a private window and sign in at photos.google.com. Cookies from Chrome can stop working within hours.</li>
        <li>Export that site's cookies in Netscape format, e.g. with “Get cookies.txt LOCALLY”.</li>
        <li>Close the window without signing out, upload the file here, then delete it from your computer.</li>
      </ol>
      <label>
        cookies.txt
        <input type="file" accept=".txt" onChange={(e) => {
          const input = e.target, file = input.files?.[0];
          if (!file) return;
          act("Signed in. The cookies are saved.", async () => {
            await api("/cookies", "POST", { content: await file.text() });
            input.value = "";
            await reload();
          });
        }} />
      </label>
    </Section>
  );
}

export function ScheduleForm({ settings, reload }: Props) {
  const [interval, setIntervalMinutes] = useState(settings.interval_minutes);
  const [includeNew, setIncludeNew] = useState(settings.include_new);
  const [followRenames, setFollowRenames] = useState(settings.follow_renames);
  const [result, act] = useAction();
  return (
    <Section title="Schedule and behaviour" result={result}
      onSubmit={() => act("Saved.", () => api("/settings/schedule", "PUT",
        { interval_minutes: interval, include_new: includeNew, follow_renames: followRenames }).then(reload))}>
      <label>
        Check for changes
        <select value={interval} onChange={(e) => setIntervalMinutes(Number(e.target.value))}>
          <option value={15}>every 15 minutes</option>
          <option value={60}>every hour</option>
          <option value={360}>every 6 hours</option>
          <option value={720}>every 12 hours</option>
          <option value={1440}>once a day</option>
        </select>
      </label>
      <label className="check">
        <input type="checkbox" checked={includeNew} onChange={(e) => setIncludeNew(e.target.checked)} />
        <span>Synchronise new albums automatically</span>
      </label>
      <label className="check">
        <input type="checkbox" checked={followRenames} onChange={(e) => setFollowRenames(e.target.checked)} />
        <span>Rename the Immich album when you rename it in Google Photos</span>
      </label>
      {followRenames && <p className="muted">Your API key also needs album.update.</p>}
      <p className="muted">All albums are rechecked once a day.</p>
      <div className="row"><button className="primary">Save</button></div>
    </Section>
  );
}

export function MailForm({ settings, reload }: Props) {
  const { has_password, ...saved } = settings.smtp;
  const [smtp, setSmtp] = useState<Smtp>(saved);
  const [password, setPassword] = useState("");
  const [options, setOptions] = useState<MailOptions>(settings.mail);
  const [result, act] = useAction();
  const body = { ...smtp, password };
  const option = (name: "cookies" | "errors" | "recovery", label: string) => (
    <label className="check">
      <input type="checkbox" checked={options[name]} onChange={(e) => setOptions({ ...options, [name]: e.target.checked })} />
      <span>{label}</span>
    </label>
  );
  const text = (name: "host" | "username" | "sender" | "recipient", label: string, type = "text", required = false) => (
    <label>
      {label}
      <input type={type} required={required} value={smtp[name]} onChange={(e) => setSmtp({ ...smtp, [name]: e.target.value })} />
    </label>
  );
  return (
    <Section title="E-mail" result={result}
      onSubmit={() => act("Saved.", () => api("/settings/smtp", "PUT", body)
        .then(() => api("/settings/mail", "PUT", options))
        .then(() => { setPassword(""); return reload(); }))}>
      <label className="check switch">
        <input type="checkbox" role="switch" checked={options.enabled}
          onChange={(e) => setOptions({ ...options, enabled: e.target.checked })} />
        <span>Send e-mail</span>
      </label>
      {!options.enabled && <p className="muted">No messages are sent. Your mail settings are kept.</p>}
      <div hidden={!options.enabled}>
      <fieldset>
        <legend>Send a message when</legend>
        {option("cookies", "the Google cookies have expired")}
        {option("errors", "syncing fails twice in a row for another reason")}
        {option("recovery", "it works again after a problem")}
      </fieldset>
      <label>
        While a problem lasts
        <select value={options.remind_hours} onChange={(e) => setOptions({ ...options, remind_hours: Number(e.target.value) })}>
          <option value={0}>tell me once</option>
          <option value={6}>remind me every 6 hours</option>
          <option value={24}>remind me every day</option>
          <option value={72}>remind me every 3 days</option>
          <option value={168}>remind me every week</option>
        </select>
      </label>
      <label>
        Summary of what was added
        <select value={options.summary} onChange={(e) => setOptions({ ...options, summary: e.target.value as MailOptions["summary"] })}>
          <option value="off">never</option>
          <option value="daily">every day</option>
          <option value="weekly">every week</option>
        </select>
      </label>
      {text("host", "SMTP server")}
      <label>
        Security
        <select value={smtp.security} onChange={(e) => setSmtp({ ...smtp, security: e.target.value as Smtp["security"] })}>
          <option value="starttls">STARTTLS (usually port 587)</option>
          <option value="ssl">TLS (usually port 465)</option>
          <option value="none">none (unencrypted, only for a server on this machine)</option>
        </select>
      </label>
      <label>
        Port
        <input type="number" min={1} max={65535} required value={smtp.port} onChange={(e) => setSmtp({ ...smtp, port: Number(e.target.value) })} />
      </label>
      {text("username", "User name")}
      <label>
        Password
        <input type="password" autoComplete="off" placeholder={has_password ? "saved — leave empty to keep" : ""}
          value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {text("sender", "From (empty: the user name)", "email")}
      {text("recipient", "Send to", "email")}
      </div>
      <div className="row">
        <button className="primary">Save</button>
        {options.enabled && (
          <button type="button" onClick={() => act("Test message sent.", () => api("/settings/smtp/test", "POST", body))}>
            Send test message
          </button>
        )}
      </div>
    </Section>
  );
}

function AccountForm({ settings, reload }: Props) {
  const [username, setUsername] = useState(settings.username);
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [result, act] = useAction();
  return (
    <Section title="Login" result={result}
      onSubmit={() => act("Saved.", () => api("/account", "PUT", { current_password: current, username, password })
        .then(() => { setCurrent(""); setPassword(""); return reload(); }))}>
      <label>User name
        <input autoComplete="username" required maxLength={64} value={username} onChange={(e) => setUsername(e.target.value)} />
      </label>
      <label>Current password
        <input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
      </label>
      <label>New password (empty: keep it)
        <input type="password" autoComplete="new-password" minLength={12} maxLength={200} value={password}
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <div className="row"><button className="primary">Save</button></div>
    </Section>
  );
}
