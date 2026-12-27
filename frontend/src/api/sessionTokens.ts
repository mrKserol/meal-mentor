import type { AuthResponse } from "../types/auth";

const ACCESS_KEY = "meal_mentor_access_token";
const REFRESH_KEY = "meal_mentor_refresh_token";
export const SESSION_KEY = "meal_mentor_session_id";
export const SESSION_EXPIRED_EVENT = "mealmentor:session-expired";
const EXPIRED_NOTICE = "meal_mentor_session_expired";

export class SessionExpiredError extends Error {
  constructor() {
    super("Сессия истекла. Войдите снова, чтобы продолжить.");
    this.name = "SessionExpiredError";
  }
}

export function tokenSubject(token: string | null): string | null {
  try {
    if (!token) return null;
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.sub === "string" ? payload.sub : null;
  } catch { return null; }
}

export function sameAccount(first: string | null, second: string | null): boolean {
  if (!first || !second) return false;
  const subject = tokenSubject(first);
  return first === second || Boolean(subject && subject === tokenSubject(second));
}

export function getSessionTokens() {
  const accessToken = localStorage.getItem(ACCESS_KEY);
  const refreshToken = localStorage.getItem(REFRESH_KEY);
  return {
    accessToken, refreshToken,
    sessionId: localStorage.getItem(SESSION_KEY) || (accessToken || refreshToken ? "legacy" : null),
  };
}

export function saveRefreshedTokens(tokens: AuthResponse) {
  localStorage.setItem(ACCESS_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

export function startSession(tokens: AuthResponse) {
  saveRefreshedTokens(tokens);
  localStorage.setItem(SESSION_KEY, crypto.randomUUID());
  localStorage.removeItem("meal_mentor_disclaimer_accepted");
  localStorage.removeItem("meal_mentor_disclaimer_version");
  try { sessionStorage.removeItem(EXPIRED_NOTICE); } catch { /* storage unavailable */ }
}

export function clearSession(expired = false) {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(SESSION_KEY);
  localStorage.removeItem("meal_mentor_disclaimer_accepted");
  localStorage.removeItem("meal_mentor_disclaimer_version");
  if (expired) {
    try { sessionStorage.setItem(EXPIRED_NOTICE, "true"); } catch { /* storage unavailable */ }
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
}

export function sessionExpiredNotice(): boolean {
  try { return sessionStorage.getItem(EXPIRED_NOTICE) === "true"; } catch { return false; }
}
