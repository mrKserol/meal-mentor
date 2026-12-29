import { useSyncExternalStore } from "react";

type Theme = "light" | "dark";
const key = "meal_mentor_ui_theme";
const system = window.matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();

function readPreference(): Theme | null {
  try {
    const value = localStorage.getItem(key);
    return value === "dark" || value === "light" ? value : null;
  } catch {
    return null;
  }
}

let preference = readPreference();
const current = (): Theme => preference ?? (system.matches ? "dark" : "light");

function applyTheme() {
  const dark = current() === "dark";
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#192b29" : "#ffffff");
  listeners.forEach(listener => listener());
}

function syncStorage(event: StorageEvent) {
  if (event.key === key || event.key === null) {
    preference = readPreference();
    applyTheme();
  }
}

export function initializeTheme() {
  applyTheme();
  system.addEventListener("change", applyTheme);
  window.addEventListener("storage", syncStorage);
  import.meta.hot?.dispose(() => {
    system.removeEventListener("change", applyTheme);
    window.removeEventListener("storage", syncStorage);
  });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useTheme() {
  const theme = useSyncExternalStore(subscribe, current);
  function toggleTheme() {
    preference = current() === "light" ? "dark" : "light";
    applyTheme();
    try {
      localStorage.setItem(key, preference);
    } catch {
      // The current tab still supports theme changes without persistence.
    }
  }
  return { theme, toggleTheme };
}
