export type Theme = "light" | "dark";
const KEY = "nationality-rag:theme";

/** The saved choice, or the system setting if the user hasn't picked one. */
export function currentTheme(): Theme {
  const saved = localStorage.getItem(KEY);
  if (saved === "light" || saved === "dark") return saved;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(theme: Theme, save = false): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
  if (save) localStorage.setItem(KEY, theme);
}
