import axios from "axios";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { beginGoogleOIDC } from "../api/googleAuth";
import { sessionExpiredNotice } from "../api/sessionTokens";
import googleSignInIcon from "../assets/google-sign-in.png";
import yandexSignInIcon from "../assets/yandex-id-sign-in.svg";
import { LegalLinks } from "../components/legal/LegalLinks";
import { InstallPwaHint } from "../components/InstallPwaHint";
import { useAuth } from "../hooks/useAuth";
import { PublicPage } from "../components/layout/PublicPage";
import { Button, Panel } from "../components/ui";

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
    <PublicPage>
      <Panel className="text-center">
        <img className="mx-auto mb-4 h-28 w-28 object-contain" src="/meal-mentor-mascot.png" alt="" />
        <h1>Вход в Meal Mentor</h1>
        <p className="mm-note mt-2">Ваш персональный AI-нутрициолог</p>
        <div className="mt-6 grid gap-3">
          {sessionExpiredNotice() && <p role="status" className="mm-notice">Сессия истекла. Войдите в прежний аккаунт, чтобы продолжить работу с сохранённым черновиком.</p>}
          {error && <p role="alert" className="mm-alert">{error}</p>}
          <Button className="min-h-[52px]" onClick={onYandexOAuth}>
            <img src={yandexSignInIcon} alt="" className="h-5 w-5 shrink-0" />
            Войти через Яндекс ID
          </Button>
          <Button className="min-h-[52px]" variant="soft" busy={googlePending} onClick={() => void onGoogleOAuth()}>
            {!googlePending && <img src={googleSignInIcon} alt="" className="h-5 w-5 shrink-0" />}
            Войти через Google
          </Button>
        </div>
        <div className="mt-6 border-t border-outline-variant pt-3"><LegalLinks /></div>
      </Panel>
      <p className="mm-note mt-5 text-center">© 2026 Meal Mentor. Разработка: Алмаз Садыков</p>
      <InstallPwaHint />
    </PublicPage>
  );
}
