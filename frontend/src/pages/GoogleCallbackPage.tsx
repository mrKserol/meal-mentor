import { SignInStatus } from "../components/layout/PublicPage";
import axios from "axios";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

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

  return <SignInStatus provider="Google" error={error} />;
}
