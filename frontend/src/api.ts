export type Run = { time: number; ok: boolean; error: string | null; signed_out: boolean };
export type RunRecord = {
  time: number;
  duration: number;
  ok: boolean;
  error: string | null;
  checked: number;
  failed: number;
  added: number;
  created: number;
  renamed: number;
};
export type Status = {
  configured: boolean;
  setup_pending: boolean;
  running: "sync" | "preview" | null;
  last_run: Run | null;
  next_run: number | null;
  messages: { time: number; level: string; text: string }[];
  session: {
    uploaded: number | null;
    refresh: { time: number; ok: boolean; renewed: number | null } | null;
    signed_out_since: number | null;
  };
};
export type Album = {
  key: string;
  title: string;
  count: number | null;
  found: number | null;
  total: number | null;
  error: string | null;
  enabled: boolean;
};
export type Smtp = {
  host: string;
  port: number;
  security: "starttls" | "ssl" | "none";
  username: string;
  sender: string;
  recipient: string;
};
export type MailOptions = {
  enabled: boolean;
  cookies: boolean;
  errors: boolean;
  recovery: boolean;
  remind_hours: number;
  summary: "off" | "daily" | "weekly";
};
export type Settings = {
  immich_url: string;
  has_api_key: boolean;
  interval_minutes: number;
  include_new: boolean;
  follow_renames: boolean;
  smtp: Smtp & { has_password: boolean };
  mail: MailOptions;
  has_cookies: boolean;
  username: string;
};

export let onSignedOut = () => {};
export const whenSignedOut = (handler: () => void) => {
  onSignedOut = handler;
};

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch("/api" + path, {
    method,
    headers: { "X-GPIA": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== "/login") onSignedOut();
    throw new Error(data.detail ?? `Request failed (${response.status})`);
  }
  return data as T;
}
