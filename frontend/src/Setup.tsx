import { useEffect, useState } from "react";
import { api, Settings } from "./api";
import { Brand } from "./Brand";
import { CookiesForm, ImmichForm, MailForm, ScheduleForm } from "./Settings";
import { ThemeButton } from "./Theme";

const STEPS = ["Account", "Immich", "Behaviour", "Cookies", "E-mail"];

function AccountStep({ done }: { done: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  return (
    <form className="panel" onSubmit={(e) => {
      e.preventDefault();
      if (password !== repeat) return setError("The passwords differ");
      api("/setup", "POST", { username, password }).then(done, (x: Error) => setError(x.message));
    }}>
      <h2>Create your login</h2>
      <p className="muted">This can be done only once.</p>
      <label>User name
        <input autoComplete="username" required maxLength={64} value={username} onChange={(e) => setUsername(e.target.value)} />
      </label>
      <label>Password (at least 12 characters)
        <input type="password" autoComplete="new-password" required minLength={12} maxLength={200} value={password}
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <label>Repeat password
        <input type="password" autoComplete="new-password" required value={repeat} onChange={(e) => setRepeat(e.target.value)} />
      </label>
      <button className="primary">Create and continue</button>
      <p role="alert" className="bad">{error}</p>
    </form>
  );
}

export function Setup({ needsAccount, accountCreated, done }: {
  needsAccount: boolean; accountCreated: () => void; done: () => void;
}) {
  const [step, setStep] = useState(needsAccount ? 0 : 1);
  const [settings, setSettings] = useState<Settings>();
  const [error, setError] = useState("");
  const load = () => api<Settings>("/settings").then(setSettings, (e: Error) => setError(e.message));
  useEffect(() => { if (step > 0) load(); }, [step]);

  const ready = settings && (step !== 1 || settings.has_api_key) && (step !== 3 || settings.has_cookies);
  const next = () => {
    if (step < STEPS.length - 1) return setStep(step + 1);
    api("/setup/finish", "POST").then(done, (e: Error) => setError(e.message));
  };

  return (
    <main className="setup">
      <ThemeButton className="theme-corner" />
      <h1><Brand /></h1>
      <p className="muted">Five short steps and your albums start syncing.</p>
      <ol className="steps">
        {STEPS.map((name, i) => <li key={name} aria-current={i === step ? "step" : undefined}>{name}</li>)}
      </ol>
      {step === 0 && <AccountStep done={() => { accountCreated(); setStep(1); }} />}
      {step > 0 && !settings && <p className="panel">{error || "Loading…"}</p>}
      {settings && step === 1 && <ImmichForm settings={settings} reload={load} />}
      {settings && step === 2 && <ScheduleForm settings={settings} reload={load} />}
      {settings && step === 3 && <CookiesForm settings={settings} reload={load} />}
      {settings && step === 4 && <MailForm settings={settings} reload={load} />}
      {step > 0 && (
        <>
          <p className="muted">
            {step === 1 ? "Save your Immich settings to continue." :
             step === 3 ? "Upload your cookies to continue." :
             step === 4 ? "E-mail is optional. Save it first if you filled it in." : "Save your changes before continuing."}
          </p>
          <div className="row">
            {step > 1 && <button onClick={() => setStep(step - 1)}>Back</button>}
            <button className="primary" disabled={!ready} onClick={next}>
              {step === STEPS.length - 1 ? "Finish and start syncing" : "Next"}
            </button>
          </div>
          <p role="alert" className="bad">{error}</p>
        </>
      )}
    </main>
  );
}
