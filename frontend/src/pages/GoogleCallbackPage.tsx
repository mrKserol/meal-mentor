import axios from "axios";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { linkGoogle, takeGoogleFlow } from "../api/googleAuth";
import { useAuth } from "../hooks/useAuth";

export function GoogleCallbackPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { getAccessToken, isAuthenticated, isLoading, loginWithGoogle } = useAuth();
  const started = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [linked, setLinked] = useState(false);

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
          create_account: flow.register,
        };
        if (flow.link) {
          const accessToken = getAccessToken();
          if (!isAuthenticated || !accessToken) {
            setError("Войдите в Meal Mentor прежним способом и повторите привязку из профиля.");
            return;
          }
          await linkGoogle(payload, accessToken);
          setLinked(true);
          return;
        }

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
  }, [getAccessToken, isAuthenticated, isLoading, loginWithGoogle, navigate, params]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-surface p-6">
      <div className="w-full max-w-md rounded-xl border border-outline-variant bg-white p-6 text-center">
        <h1 className="mb-2 text-h3 font-semibold">Вход через Google</h1>
        <p role={error ? "alert" : "status"} className="text-on-surface-variant">
          {error ?? (linked ? "Аккаунт Google привязан. Теперь через него можно войти в этот дневник." : "Завершаем вход через Google…")}
        </p>
        {error || linked ? (
          <Link className="mt-4 inline-block font-semibold text-primary underline" to={isAuthenticated ? "/onboarding/profile" : "/login"} replace>
            {isAuthenticated ? "Вернуться в профиль" : "Вернуться ко входу"}
          </Link>
        ) : null}
      </div>
    </main>
  );
}
