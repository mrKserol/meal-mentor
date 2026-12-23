import axios from "axios";
import { useState } from "react";

import { beginGoogleOIDC } from "../api/googleAuth";
import { useAuth } from "../hooks/useAuth";

export function GoogleLinkCard() {
  const { getAccessToken, validateSession } = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function connect() {
    setPending(true);
    setError(null);
    try {
      const sessionOk = await validateSession();
      const accessToken = getAccessToken();
      if (!sessionOk || !accessToken) {
        setError("Сессия истекла. Войдите в Meal Mentor ещё раз.");
        setPending(false);
        return;
      }
      await beginGoogleOIDC({ accessToken });
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError) && requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Не удалось начать привязку Google.");
      setPending(false);
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
      <h2 className="text-lg font-semibold text-slate-900">Способы входа</h2>
      <p className="mt-1 text-sm text-slate-600">Добавьте Google, чтобы открывать этот же дневник через него.</p>
      <button
        type="button"
        disabled={pending}
        onClick={() => void connect()}
        className="mt-4 rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-900 hover:bg-slate-50 disabled:opacity-60"
      >
        Привязать Google
      </button>
      {error ? <p role="alert" className="mt-3 text-sm text-red-700">{error}</p> : null}
    </section>
  );
}
