import { PublicPage } from "../layout/PublicPage";
import { Button, Panel } from "../ui";
import axios from "axios";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { acceptConsent } from "../../api/consentsApi";
import { useAuth } from "../../hooks/useAuth";
import { DISCLAIMER_CONFIRMATION_TEXT, DISCLAIMER_TITLE } from "./disclaimerText";
import { DisclaimerTextBlock } from "./DisclaimerTextBlock";

interface DisclaimerScreenProps {
  currentVersion: string;
  onAccepted?: () => void;
}

export function DisclaimerScreen({ currentVersion, onAccepted }: DisclaimerScreenProps) {
  const navigate = useNavigate();
  const { getAccessToken, logout } = useAuth();
  const [checked, setChecked] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAccept = async () => {
    if (!checked || loading) return;

    const accessToken = getAccessToken();
    if (!accessToken) {
      navigate("/login", { replace: true });
      return;
    }

    setLoading(true);
    setError(null);
    try {
      await acceptConsent(accessToken, {
        consent_type: "disclaimer",
        consent_version: currentVersion,
      });
      onAccepted?.();
      navigate("/onboarding/profile", { replace: true });
    } catch (requestError) {
      if (axios.isAxiosError(requestError) && requestError.response?.data?.detail) {
        setError(String(requestError.response.data.detail));
      } else {
        setError("Не удалось сохранить согласие. Попробуйте ещё раз.");
      }
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <PublicPage wide>
      <Panel>
        <h1>{DISCLAIMER_TITLE}</h1>
        <DisclaimerTextBlock className="mt-6" />
        <label className="mt-6 flex cursor-pointer items-start gap-3 rounded-xl bg-surface p-4 text-sm leading-6">
          <input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)}
            className="mt-1 h-5 w-5 shrink-0" />
          <span>{DISCLAIMER_CONFIRMATION_TEXT}</span>
        </label>
        {error && <p role="alert" className="mm-alert mt-3">{error}</p>}
        <div className="mt-4 grid gap-3 sm:flex sm:justify-end">
          <Button variant="quiet" onClick={() => void handleCancel()} disabled={loading}>Отмена</Button>
          <Button onClick={() => void handleAccept()} disabled={!checked} busy={loading}>
            {loading ? "Сохраняем..." : "Регистрация"}
          </Button>
        </div>
      </Panel>
    </PublicPage>
  );
}
