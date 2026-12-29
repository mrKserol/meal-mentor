import { Dialog } from "../ui/Dialog";
import axios from "axios";
import type { ChangeEvent } from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, ImagePlus, Loader2 } from "lucide-react";

import { analyzeProductLabel } from "../../api/authApi";
import { useAuth } from "../../hooks/useAuth";

type Phase = "pick" | "loading" | "done" | "error";

const INVITE =
  "Сфотографируй этикетку с составом продукта, и я проанализирую ингредиенты";

interface CompositionLabelModalProps {
  open: boolean;
  onClose: () => void;
}

export function CompositionLabelModal({ open, onClose }: CompositionLabelModalProps) {
  const { validateSession, getAccessToken } = useAuth();
  const [phase, setPhase] = useState<Phase>("pick");
  const [resultText, setResultText] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const reset = useCallback(() => {
    setPhase("pick");
    setResultText("");
    setErrorMessage(null);
  }, []);

  useEffect(() => {
    if (open) reset();
  }, [open, reset]);

  const runAnalysis = async (file: File) => {
    setPhase("loading");
    setErrorMessage(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        throw new Error("Сессия истекла. Войдите снова.");
      }
      const token = getAccessToken();
      if (!token) {
        throw new Error("Нет авторизации.");
      }
      const res = await analyzeProductLabel(token, file);
      setResultText(res.text);
      setPhase("done");
    } catch (err) {
      if (axios.isAxiosError(err)) {
        const d = err.response?.data as { detail?: unknown } | undefined;
        let detail = "";
        if (d && typeof d === "object" && "detail" in d) {
          const raw = d.detail;
          detail = Array.isArray(raw)
            ? raw.map((x) => (typeof x === "object" && x && "msg" in x ? String((x as { msg: unknown }).msg) : String(x))).join(" ")
            : String(raw ?? "");
        }
        setErrorMessage(detail || err.message || "Не удалось проанализировать изображение.");
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Не удалось проанализировать изображение.");
      }
      setPhase("error");
    }
  };

  const onFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    void runAnalysis(file);
  };

  if (!open) return null;

  return (
    <Dialog open={open} dismissOnBackdrop onClose={onClose} className="meal-sheet" title="Состав продукта">
        <div className="meal-body">
          {phase === "pick" ? (
            <div className="space-y-5">
              <p className="text-center text-base leading-relaxed text-mm-ink">{INVITE}</p>
              <div className="flex flex-col gap-3 sm:flex-row sm:justify-center">
                <button
                  type="button"
                  onClick={() => cameraInputRef.current?.click()}
                  className="mm-button mm-primary flex-1"
                >
                  <Camera className="h-5 w-5 shrink-0" aria-hidden />
                  Сфотографировать
                </button>
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="mm-button mm-soft flex-1"
                >
                  <ImagePlus className="h-5 w-5 shrink-0" aria-hidden />
                  Загрузить файл
                </button>
              </div>
              <input
                ref={cameraInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/*"
                capture="environment"
                className="hidden"
                onChange={onFileChange}
              />
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/*"
                className="hidden"
                onChange={onFileChange}
              />
            </div>
          ) : null}

          {phase === "loading" ? (
            <div role="status" className="flex flex-col items-center justify-center gap-4 py-10 text-mm-muted text-center">
              <Loader2 className="h-10 w-10 motion-safe:animate-spin text-mm-accent" aria-hidden />
              <p className="text-center text-sm font-medium">Анализирую этикетку…</p>
            </div>
          ) : null}

          {phase === "done" ? (
            <div className="space-y-4">
              <pre className="font-sans whitespace-pre-wrap break-words rounded-xl bg-mm-bg p-4 text-sm leading-relaxed text-mm-ink">
                {resultText}
              </pre>
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  onClick={reset}
                  className="mm-button mm-soft flex-1"
                >
                  Другое фото
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  className="mm-button mm-primary flex-1"
                >
                  Закрыть
                </button>
              </div>
            </div>
          ) : null}

          {phase === "error" ? (
            <div className="space-y-4">
              <p role="alert" className="meal-error">
                {errorMessage}
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  onClick={reset}
                  className="mm-button mm-soft flex-1"
                >
                  Попробовать снова
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  className="mm-button mm-soft flex-1"
                >
                  Закрыть
                </button>
              </div>
            </div>
          ) : null}
        </div>
    </Dialog>
  );
}
