import axios from "axios";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { beginGoogleOIDC } from "../api/googleAuth";
import { InstallPwaHint } from "../components/InstallPwaHint";
import { useAuth } from "../hooks/useAuth";
import mentorLoginLogo from "../assets/meal-mentor-login-logo.png";

export function LoginPage() {
  const { isAuthenticated } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [googlePending, setGooglePending] = useState(false);
  const yandexClientId = import.meta.env.VITE_YANDEX_CLIENT_ID ?? "";
  const yandexRedirectUri = import.meta.env.VITE_YANDEX_REDIRECT_URI ?? "";
  const yandexScopes = (import.meta.env.VITE_YANDEX_SCOPES ?? "").trim();

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />;
  }

  const onYandexOAuth = () => {
    if (!yandexClientId || !yandexRedirectUri) {
      setError("Яндекс OAuth не настроен. Проверьте VITE_YANDEX_CLIENT_ID и VITE_YANDEX_REDIRECT_URI.");
      return;
    }
    if (!yandexScopes) {
      setError("Яндекс OAuth не настроен. Задайте VITE_YANDEX_SCOPES (например: login:info login:email login:avatar login:birthday).");
      return;
    }
    setError(null);
    const state = crypto.randomUUID();
    sessionStorage.setItem("yandex_oauth_state", state);

    const params = new URLSearchParams({
      response_type: "code",
      client_id: yandexClientId,
      redirect_uri: yandexRedirectUri,
      scope: yandexScopes,
      state,
    });

    window.location.href = `https://oauth.yandex.ru/authorize?${params.toString()}`;
  };

  const onGoogleOAuth = async (register: boolean) => {
    setError(null);
    setGooglePending(true);
    try {
      await beginGoogleOIDC({ register });
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError) && requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Не удалось начать вход через Google.");
      setGooglePending(false);
    }
  };

  return (
    <div className="font-body-md text-on-surface min-h-screen flex items-center justify-center p-margin relative bg-surface">
      <div className="fixed top-0 left-0 w-full h-full pointer-events-none -z-10 overflow-hidden opacity-40">
        <div className="absolute top-[-10%] right-[-5%] w-[400px] h-[400px] bg-primary-container/10 rounded-full blur-3xl" />
        <div className="absolute bottom-[-5%] left-[-5%] w-[300px] h-[300px] bg-tertiary-container/10 rounded-full blur-3xl" />
        <div className="absolute top-20 left-20 text-primary-container/20 rotate-12">
          <span className="material-symbols-outlined text-[64px]" style={{ fontVariationSettings: "'FILL' 1" }}>
            eco
          </span>
        </div>
        <div className="absolute bottom-40 right-20 text-secondary-container/30 -rotate-12">
          <span className="material-symbols-outlined text-[48px]" style={{ fontVariationSettings: "'FILL' 1" }}>
            nutrition
          </span>
        </div>
        <div className="absolute top-1/2 left-10 text-primary/10">
          <span className="material-symbols-outlined text-[56px]">monitoring</span>
        </div>
      </div>

      <main className="w-full max-w-[420px] z-10">
        <div className="flex flex-col items-center mb-xl">
          <div className="w-32 h-32 mb-md bg-white rounded-2xl shadow-[0_8px_24px_rgba(46,204,113,0.18)] flex items-center justify-center overflow-hidden border border-outline-variant/30">
            <img
              alt="Robot Mentor Logo"
              className="w-28 h-28 object-contain"
              src={mentorLoginLogo}
            />
          </div>
          <h1 className="font-h1 text-h1 text-on-surface mb-xs">Вход в Meal Mentor</h1>
          <p className="font-body-md text-on-surface-variant text-center px-lg">
            Ваш персональный AI-нутрициолог
          </p>
        </div>

        <div className="bg-surface-container-lowest rounded-xl border border-outline-variant/50 p-lg shadow-[0_8px_32px_rgba(0,0,0,0.05)]">
          {error ? <p className="mb-4 text-label-sm text-error">{error}</p> : null}

          <button
            type="button"
            onClick={() => onYandexOAuth()}
            className="w-full bg-[#FC3F1D] hover:opacity-90 text-white py-4 rounded-lg font-h3 text-h3 font-semibold transition shadow-[0_4px_14px_rgba(252,63,29,0.25)]"
          >
            Войти через Яндекс ID
          </button>

          <button
            type="button"
            onClick={() => void onGoogleOAuth(false)}
            disabled={googlePending}
            className="mt-3 w-full rounded-lg border border-outline-variant bg-white py-4 font-semibold text-on-surface transition hover:bg-surface disabled:opacity-60"
          >
            Войти через Google
          </button>
          <button
            type="button"
            onClick={() => void onGoogleOAuth(true)}
            disabled={googlePending}
            className="mt-3 text-sm font-semibold text-primary underline disabled:opacity-60"
          >
            Создать аккаунт через Google
          </button>
          <p className="mt-3 text-sm text-on-surface-variant">
            Уже есть дневник? Войдите привычным способом и привяжите Google в профиле.
          </p>

          <div className="relative bg-secondary-container/30 p-md rounded-xl border border-secondary-container/50 flex gap-md items-start mt-lg">
            <p className="font-body-md text-label-sm text-on-secondary-container">
              © 2026 Meal Mentor. Разработка: Алмаз Садыков Telegram: @KritBong
            </p>
          </div>
        </div>
      </main>

      <InstallPwaHint />
    </div>
  );
}
