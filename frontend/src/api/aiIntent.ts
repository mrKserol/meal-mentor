import { tokenSubject } from "./sessionTokens";

// A lost response leaves only a scoped digest and UUID, never a message or image.
// Axios retries a 401 inside send(), with the same body and headers.
export async function withAIIntent<T>(
  token: string, kind: string, input: string | Blob, send: (id: string) => Promise<T>,
): Promise<T> {
  const account = tokenSubject(token);
  if (!account) throw new Error("Не удалось определить аккаунт.");
  const bytes = typeof input === "string" ? new TextEncoder().encode(input) : await input.arrayBuffer();
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const key = `mealmentor:intent:${account}:${kind}:${Array.from(hash).join(".")}`;
  const claim = () => {
    const id = localStorage.getItem(key) ?? crypto.randomUUID();
    localStorage.setItem(key, id);
    return id;
  };
  const id = navigator.locks ? await navigator.locks.request(key, claim) : claim();
  const result = await send(id);
  if (localStorage.getItem(key) === id) localStorage.removeItem(key);
  return result;
}
