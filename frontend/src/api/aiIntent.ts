import { tokenSubject } from "./sessionTokens";

async function intentKey(token: string, kind: string, input: string | Blob) {
  const account = tokenSubject(token);
  if (!account) throw new Error("Не удалось определить аккаунт.");
  const bytes = typeof input === "string" ? new TextEncoder().encode(input) : await input.arrayBuffer();
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return `mealmentor:intent:${account}:${kind}:${Array.from(hash).join(".")}`;
}

// Only pre-6E pending drafts lack their own UUID. Never consult this for new meals.
export async function legacyTextId(token: string, payload: string) {
  return localStorage.getItem(await intentKey(token, "text", payload));
}

// Non-meal requests have no shared editable draft. Keep a tab's outstanding
// retry even when another tab receives the response and clears the shared key.
export async function withAIIntent<T>(
  token: string, kind: string, input: string | Blob, send: (id: string) => Promise<T>,
): Promise<T> {
  const key = await intentKey(token, kind, input);
  const tab = sessionStorage;
  const claim = () => {
    const pending = tab.getItem(key);
    if (pending) return pending;
    const id = localStorage.getItem(key) ?? crypto.randomUUID();
    localStorage.setItem(key, id);
    tab.setItem(key, id);
    return id;
  };
  const id = navigator.locks ? await navigator.locks.request(key, claim) : claim();
  const result = await send(id);
  if (tab.getItem(key) === id) tab.removeItem(key);
  if (localStorage.getItem(key) === id) localStorage.removeItem(key);
  return result;
}
