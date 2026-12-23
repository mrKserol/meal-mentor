import axios from "axios";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { takeGoogleFlow } from "../api/googleAuth";
import { useAuth } from "../hooks/useAuth";

export function GoogleCallbackPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { isAuthenticated, isLoading, loginWithGoogle } = useAuth();
  const started = useRef(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (started.current || isLoading) return;
    started.current = true;

    const finish = async () => {
      try {
        const flow = takeGoogleFlow();
        const code = params.get("code");
        const state = params.get("state");
        window.history.replaceState(window.history.state, "", window.location.pathname);

        if (!flow || !state || state !== flow.state) {
          setError("Сеанс Google не найден или истёк. Начните заново.");
          return;
        }
        if (params.has("error") || !code) {
          setError("Вход через Google отменён или не завершён.");
          return;
        }

        const payload = {
          code,
          state,
          code_verifier: flow.code_verifier,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        };

        if (isAuthenticated) {
          navigate("/dashboard", { replace: true });
          return;
        }
        const result = await loginWithGoogle(payload);
        navigate(result.isNewUser || !result.profileCompleted ? "/onboarding/profile" : "/dashboard", { replace: true });
      } catch (requestError) {
        const detail = axios.isAxiosError(requestError) && requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "Не удалось завершить вход через Google.");
      }
    };

    void finish();
  }, [isAuthenticated, isLoading, loginWithGoogle, navigate, params]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-surface p-6">
      <div className="w-full max-w-md rounded-xl border border-outline-variant bg-white p-6 text-center">
        <h1 className="mb-2 text-h3 font-semibold">Вход через Google</h1>
        <p role={error ? "alert" : "status"} className="text-on-surface-variant">
          {error ?? "Завершаем вход через Google…"}
        </p>
        {error ? (
          <Link className="mt-4 inline-block font-semibold text-primary underline" to="/login" replace>
            Вернуться ко входу
          </Link>
        ) : null}
      </div>
    </main>
  );
}
