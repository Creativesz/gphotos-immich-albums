// Light or dark. Without a choice the page follows the system; a choice is remembered in this browser.
const root = document.documentElement;
const LABEL = "Switch between light and dark";

try {
  const saved = localStorage.getItem("theme");
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;
} catch {
  // storage blocked: follow the system
}

function toggle() {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try {
    localStorage.setItem("theme", root.dataset.theme);
  } catch {
    // storage blocked: the choice lasts until the page is reloaded
  }
}

export function ThemeButton({ className = "theme" }: { className?: string }) {
  return (
    <button type="button" className={className} aria-label={LABEL} title={LABEL} onClick={toggle}>
      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
        <circle cx="8" cy="8" r="6.25" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <path d="M8 2a6 6 0 0 1 0 12z" fill="currentColor" />
      </svg>
    </button>
  );
}
