import axios from "axios";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { beginGoogleOIDC } from "../api/googleAuth";
import { sessionExpiredNotice } from "../api/sessionTokens";
import googleSignInIcon from "../assets/google-sign-in.png";
import mentorLoginLogo from "../assets/meal-mentor-login-logo.png";
import yandexSignInIcon from "../assets/yandex-id-sign-in.svg";
import { LegalLinks } from "../components/legal/LegalLinks";
import { InstallPwaHint } from "../components/InstallPwaHint";
import { useAuth } from "../hooks/useAuth";

const signInButtonClass =
  "flex min-h-[52px] w-full items-center justify-center rounded-lg border border-outline bg-white px-2 py-2 font-body-md text-[15px] font-semibold leading-5 text-on-surface transition-colors hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-60 min-[360px]:text-base";

const signInContentClass = "flex w-full max-w-[13.5rem] items-center gap-2.5 text-left";
const signInIconClass = "h-5 w-5 shrink-0 object-contain";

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

  const onGoogleOAuth = async () => {
    setError(null);
    setGooglePending(true);
    try {
      await beginGoogleOIDC();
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
          {sessionExpiredNotice() && <p role="status" className="mb-4 text-sm text-slate-700">Сессия истекла. Войдите в прежний аккаунт, чтобы продолжить работу с сохранённым черновиком.</p>}
          {error ? <p className="mb-4 text-label-sm text-error">{error}</p> : null}

          <div className="grid gap-3">
            <button type="button" onClick={onYandexOAuth} className={signInButtonClass}>
              <span className={signInContentClass}>
                <img src={yandexSignInIcon} alt="" className={signInIconClass} />
                <span>Войти через Яндекс ID</span>
              </span>
            </button>

            <button
              type="button"
              onClick={() => void onGoogleOAuth()}
              disabled={googlePending}
              className={signInButtonClass}
            >
              <span className={signInContentClass}>
                <img src={googleSignInIcon} alt="" className={signInIconClass} />
                <span>Войти через Google</span>
              </span>
            </button>
          </div>
          <div className="relative bg-secondary-container/30 p-md rounded-xl border border-secondary-container/50 flex gap-md items-start mt-lg">
            <p className="font-body-md text-label-sm text-on-secondary-container">
              © 2026 Meal Mentor. Разработка: Алмаз Садыков
            </p>
          </div>
        </div>
        <div className="mt-lg"><LegalLinks /></div>
      </main>

      <InstallPwaHint />
    </div>
  );
}
