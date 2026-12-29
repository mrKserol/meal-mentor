import { SignInStatus } from "../components/layout/PublicPage";
import axios from "axios";
import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";

export function YandexCallbackPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { isAuthenticated, loginWithYandex } = useAuth();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const run = async () => {
      const oauthError = params.get("error");
      if (oauthError) {
        const description = params.get("error_description");
        setError(description ? `${oauthError}: ${description}` : oauthError);
        return;
      }

      const code = params.get("code");
      const state = params.get("state");
      const savedState = sessionStorage.getItem("yandex_oauth_state");

      if (!code || !state || !savedState) {
        setError("Не хватает данных для входа через Яндекс ID. Начните заново.");
        return;
      }

      if (state !== savedState) {
        setError("Сеанс Яндекс ID не совпадает. Начните заново.");
        return;
      }

      const redirectUri = import.meta.env.VITE_YANDEX_REDIRECT_URI as string | undefined;
      if (!redirectUri) {
        setError("VITE_YANDEX_REDIRECT_URI не задан.");
        return;
      }

      try {
        const result = await loginWithYandex({
          code,
          state,
          redirect_uri: redirectUri,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        });

        sessionStorage.removeItem("yandex_oauth_state");

        if (result.isNewUser || !result.profileCompleted) {
          navigate("/onboarding/profile", { replace: true });
        } else {
          navigate("/dashboard", { replace: true });
        }
      } catch (requestError) {
        if (axios.isAxiosError(requestError)) {
          const detail = requestError.response?.data?.detail;
          if (detail) {
            setError(String(detail));
            return;
          }
          setError(
            `Не удалось подключиться к API для завершения входа через Яндекс. Проверьте VITE_API_URL: ${
              import.meta.env.VITE_API_URL || "не задан"
            }.`,
          );
        } else {
          setError("Yandex login failed.");
        }
      }
    };

    void run();
  }, [loginWithYandex, navigate, params]);

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />;
  }

  return <SignInStatus provider="Яндекс ID" error={error} />;
}
