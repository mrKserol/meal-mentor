import axios from "axios";
import type { ChangeEvent } from "react";
import { Link } from "react-router-dom";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Camera, FileUp, Loader2, PenLine, Pill, X } from "lucide-react";

import { recordWaterIntake } from "../../api/additivesApi";
import { WaterButton } from "../common/WaterButton";
import { TakeAdditiveModal } from "../additives/TakeAdditiveModal";

import {
  analyzeMealImageBase64,
  analyzeMealImageWithText,
  analyzeMealText,
  saveMyMealToDiary,
} from "../../api/mealsApi";
import { useAuth } from "../../hooks/useAuth";
import { MealGuidance } from "../meals/MealGuidance";
import { MealCompositionForm } from "../meals/MealCompositionForm";
import { MealPhotoPreview } from "../meals/MealPhotoPreview";
import {
  fileToBase64,
  recognitionIngredient,
  mealDisplayPrediction,
  parseAnalyzeResponse,
  type MealCompositionState,
} from "../../utils/mealFlow";
import {
  addPhotoDraft,
  listPhotoDrafts,
  removePhotoDraft,
  updatePhotoDraft,
  type DraftMealData,
  type PhotoMealDraft,
  type ScheduledLocal,
} from "../../utils/photoMealDrafts";
import { legacyTextId } from "../../api/aiIntent";
import { textOperationId, loadLocalMealDraft, removeLocalMealDraft, saveLocalMealDraft, type LocalMealDraft } from "../../utils/localMealDrafts";

type MealData = DraftMealData & { image_base64?: string | null };

type UiState =
  | { kind: "menu" }
  | { kind: "busy"; message: string }
  | { kind: "photo_preview" }
  | {
      kind: "recognition";
      mealData: MealData;
    }
  | {
      kind: "text";
      mode: "standalone" | "after_photo";
      hint?: string;
      previousMealData?: MealData | null;
    }
  | { kind: "confirm"; mealData: MealData }
  | { kind: "error"; message: string };

interface AddMealModalProps {
  open: boolean;
  onClose: () => void;
  onMealSaved?: () => void;
  /** YYYY-MM-DD: день записи из истории; время по умолчанию — текущее локальное. */
  mealLocalDate?: string | null;
}

function captureTimeInDiaryZone(now: Date, timezone: string | null | undefined): ScheduledLocal {
  const options = {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  } as const;
  let formatter;
  try {
    formatter = new Intl.DateTimeFormat("en-GB", { ...options, timeZone: timezone || "UTC" });
  } catch {
    formatter = new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" });
  }
  const fields = Object.fromEntries(formatter.formatToParts(now).map(({ type, value }) => [type, value]));
  return { date: `${fields.year}-${fields.month}-${fields.day}`, time: `${fields.hour}:${fields.minute}` };
}

function toMealLocalDatetime(scheduled: ScheduledLocal): string {
  return `${scheduled.date}T${scheduled.time}`;
}

function validateScheduled(scheduled: ScheduledLocal, tomorrowYmd: string): string | null {
  if (!scheduled.date || !scheduled.time) return "Укажите дату и время приёма пищи.";
  if (scheduled.date > tomorrowYmd) {
    return "Дата и время не могут быть позже завтрашнего дня.";
  }
  return null;
}

function errorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    return typeof detail === "string" ? detail : fallback;
  }
  return error instanceof Error ? error.message : fallback;
}

function tokenBelongsToDraft(token: string, userId: number): boolean {
  try {
    const subject = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).sub;
    return subject === String(userId);
  } catch {
    return false;
  }
}

function withoutPhoto(meal: MealData): DraftMealData {
  const { image_base64: _, ...data } = meal;
  return data;
}

function MealScheduledTimeBlock({
  scheduled,
  tomorrowYmd,
  onScheduledChange,
}: {
  scheduled: ScheduledLocal;
  tomorrowYmd: string;
  onScheduledChange: (next: ScheduledLocal) => void;
}) {
  return (
    <div className="space-y-2 rounded-xl border border-green-100 bg-green-50/70 p-3">
      <p className="text-center text-sm font-medium text-green-900">Прием будет записан</p>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_7.5rem] sm:items-center">
        <input
          type="date"
          value={scheduled.date}
          max={tomorrowYmd}
          onChange={(e) => {
            const v = e.target.value;
            if (!v) return;
            onScheduledChange({ ...scheduled, date: v > tomorrowYmd ? tomorrowYmd : v });
          }}
          className="box-border w-full min-w-0 max-w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
        />
        <div className="min-w-0 w-full max-w-full overflow-hidden">
          <input
            type="time"
            value={scheduled.time}
            onChange={(e) => onScheduledChange({ ...scheduled, time: e.target.value })}
            className="meal-time-input box-border w-full min-w-0 max-w-full rounded-lg border border-slate-200 bg-white px-2 py-2 text-sm sm:px-2.5"
          />
        </div>
      </div>
    </div>
  );
}

function mealIngredientsLine(mealData: MealData): string {
  const items = Object.entries(mealData.ingredients).map(([name, entry]) => recognitionIngredient(name, entry));
  return items.length > 0 ? items.join(" • ") : "—";
}

function MealPredictionConfirmStep({
  localTime,
  mealData,
  onConfirm,
  onCorrection,
}: {
  mealData: MealData;
  localTime?: string;
  onConfirm: () => void;
  onCorrection: () => void;
}) {
  const predictionTitle = mealDisplayPrediction(mealData) || "блюдо";

  return (
    <div className="space-y-4">
      <MealGuidance meal={mealData} localTime={localTime} />
      <MealPhotoPreview imageBase64={mealData.image_base64} />
      <div className="space-y-3 text-center text-sm leading-relaxed text-slate-800">
        <p>
          Похоже, что это:{" "}
          <span className="text-[15px] font-bold leading-snug text-slate-900">{predictionTitle}</span>
        </p>
        <div>
          <p className="font-medium text-slate-900">Примерный состав:</p>
          <p className="mt-1">{mealIngredientsLine(mealData)}</p>
        </div>
        <p className="font-medium text-slate-900">Я верно определил?</p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={onConfirm}
          className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700"
        >
          Да, верно
        </button>
        <button
          type="button"
          onClick={onCorrection}
          className="flex-1 rounded-xl border border-slate-200 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
        >
          Нет, коррекция
        </button>
      </div>
    </div>
  );
}

function MealCorrectionStep({
  imageBase64,
  value,
  onChange,
  onBack,
  onAnalyze,
  isAnalyzing,
  retryPending = false,
  placeholder = "Например: это цикорий, не кофе; заправка йогуртовая, не майонез",
}: {
  imageBase64?: string | null;
  value: string;
  onChange: (value: string) => void;
  onBack: () => void;
  onAnalyze: () => void;
  isAnalyzing: boolean;
  retryPending?: boolean;
  placeholder?: string;
}) {
  return (
    <div className="space-y-3">
      <MealPhotoPreview imageBase64={imageBase64} />
      <label className="block text-sm font-medium text-slate-700">Описание блюда</label>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        readOnly={retryPending}
        rows={5}
        className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-base outline-none ring-green-100 focus:border-green-600 focus:ring-2 sm:text-sm"
        placeholder={placeholder}
      />
      <div className="flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={onBack}
          disabled={isAnalyzing}
          className="flex-1 rounded-xl border border-slate-200 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          Назад
        </button>
        <button
          type="button"
          onClick={onAnalyze}
          disabled={!value.trim() || isAnalyzing}
          className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isAnalyzing ? "Анализирую…" : retryPending ? "Повторить анализ" : "Анализировать"}
        </button>
      </div>
    </div>
  );
}

export function AddMealModal({ open, onClose, onMealSaved, mealLocalDate }: AddMealModalProps) {
  const { user, validateSession, getAccessToken } = useAuth();
  const userId = user?.id;
  const [ui, setUi] = useState<UiState>({ kind: "menu" });
  const [takeAdditiveOpen, setTakeAdditiveOpen] = useState(false);
  const [waterSaving, setWaterSaving] = useState(false);
  const [textDraft, setTextDraft] = useState("");
  const [textDescription, setTextDescription] = useState("");
  const [photoComment, setPhotoComment] = useState("");
  const [drafts, setDrafts] = useState<PhotoMealDraft[]>([]);
  const [draftListError, setDraftListError] = useState<string | null>(null);
  const [textRecovery, setTextRecovery] = useState<LocalMealDraft | null>(null);
  const [activeDraft, setActiveDraft] = useState<PhotoMealDraft | null>(null);
  const [selectedImageBase64, setSelectedImageBase64] = useState<string | null>(null);
  const [correctionHistory, setCorrectionHistory] = useState<string[]>([]);
  const [inlineError, setInlineError] = useState<string | null>(null);
  const [scheduled, setScheduled] = useState<ScheduledLocal | null>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const pendingText = useRef<LocalMealDraft["pendingText"]>(undefined);
  const photoAction = useRef(false);

  const reset = useCallback(() => {
    pendingText.current = undefined;
    setUi({ kind: "menu" });
    setTextDraft("");
    setTextDescription("");
    setPhotoComment("");
    setSelectedImageBase64(null);
    setCorrectionHistory([]);
    setInlineError(null);
    setActiveDraft(null);
    setScheduled(mealLocalDate ? { date: mealLocalDate, time: captureTimeInDiaryZone(new Date(), user?.timezone).time } : null);
  }, [mealLocalDate, user?.timezone]);

  const persistComposition = (data: MealData, time = scheduled) => {
    if (userId != null && !saveLocalMealDraft(userId, activeDraft ? `photo:${activeDraft.id}` : "text", data, time)) {
      setInlineError("Не удалось сохранить черновик на устройстве. Не закрывайте страницу до записи блюда.");
    }
  };

  const beginConfirmation = (data: MealData) => {
    persistComposition(data);
    setUi({ kind: "confirm", mealData: data });
  };

  const tomorrowYmd = useMemo(() => {
    const today = captureTimeInDiaryZone(new Date(), user?.timezone).date;
    const d = new Date(today + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + 1);
    return d.toISOString().slice(0, 10);
  }, [open, user?.timezone]);

  useEffect(() => {
    if (open) {
      reset();
      setTakeAdditiveOpen(false);
      setWaterSaving(false);
    }
  }, [open, reset, userId]);

  useEffect(() => {
    if (!open || ui.kind !== "menu") return;
    let cancelled = false;
    setDrafts([]);
    setDraftListError(null);
    setTextRecovery(userId == null ? null : loadLocalMealDraft(userId, "text"));
    if (userId !== undefined) {
      void listPhotoDrafts(userId).then(
        (saved) => { if (!cancelled) setDrafts(saved); },
        () => { if (!cancelled) setDraftListError("Не удалось открыть локальные черновики."); },
      );
    }
    return () => { cancelled = true; };
  }, [open, ui.kind, userId]);

  const closeModal = useCallback(() => {
    if (!photoAction.current) onClose();
  }, [onClose]);

  const scheduleBlock =
    scheduled != null ? (
      <MealScheduledTimeBlock
        scheduled={scheduled}
        tomorrowYmd={tomorrowYmd}
        onScheduledChange={(next) => {
          setScheduled(next);
          if (ui.kind === "confirm") persistComposition(ui.mealData, next);
        }}
      />
    ) : null;

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeModal();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, closeModal]);

  const accessTokenForDraft = async (draft: PhotoMealDraft): Promise<string> => {
    const ok = await validateSession();
    const token = getAccessToken();
    if (!ok || !token || !tokenBelongsToDraft(token, draft.userId)) {
      throw new Error("Войдите в аккаунт, в котором сохранён этот черновик.");
    }
    return token;
  };

  const runPhotoAnalysis = async (correction?: string) => {
    if (!activeDraft || !selectedImageBase64 || !scheduled || photoAction.current) return;
    const scheduleError = validateScheduled(scheduled, tomorrowYmd);
    if (scheduleError) {
      setInlineError(scheduleError);
      return;
    }
    const originalUi = ui;
    let draft = activeDraft;
    const pending = draft.pendingAnalysis ?? {
      correction: correction?.trim() || undefined,
      operationId: crypto.randomUUID(),
    };
    const previous = draft.result;
    if (pending.correction && !previous) return;
    const nextHistory = pending.correction ? [...draft.corrections, pending.correction] : draft.corrections;

    photoAction.current = true;
    setInlineError(null);
    setUi({ kind: "busy", message: pending.correction ? "Учитываю коррекцию…" : "Анализирую фото…" });
    try {
      if (!draft.pendingAnalysis) {
        draft = await updatePhotoDraft(draft, { scheduled, comment: photoComment.trim(), pendingAnalysis: pending });
        setActiveDraft(draft);
      }

      const token = await accessTokenForDraft(draft);
      const raw = pending.correction
        ? await analyzeMealImageWithText(
            token, selectedImageBase64, pending.correction, previous?.ingredients, previous?.prediction,
            draft.comment || null, nextHistory, pending.operationId ?? draft.id,
          )
        : await analyzeMealImageBase64(token, selectedImageBase64, {
            comment: draft.comment || null,
            photo_draft_id: pending.operationId ?? draft.id,
          });
      const parsed = parseAnalyzeResponse(raw);
      if (parsed.status !== "success") {
        setActiveDraft(await updatePhotoDraft(draft, { pendingAnalysis: undefined }));
        setUi(originalUi);
        setInlineError(parsed.error || "Не удалось разобрать фото. Попробуйте ещё раз.");
        return;
      }

      const result: DraftMealData = {
        meal_observation: parsed.meal_observation,
        possible_allergen_sources: parsed.possible_allergen_sources,
        allergen_review: parsed.allergen_review,
        ingredients: parsed.ingredients,
        confidence: parsed.confidence,
        nutrition: parsed.nutrition,
        nutrition_complete: parsed.nutrition_complete,
        source_type: "photo",
        telegram_file_id: null,
        prediction: parsed.prediction,
        prediction_translated: parsed.prediction_translated,
        prediction_language: parsed.prediction_language,
        user_text: [draft.comment, ...nextHistory].filter(Boolean).join("\n") || null,
      };
      const saved = await updatePhotoDraft(draft, {
        result, corrections: nextHistory, pendingAnalysis: undefined,
      });
      setActiveDraft(saved);
      removeLocalMealDraft(saved.userId, `photo:${saved.id}`);
      setTextDraft("");
      setUi({ kind: "recognition", mealData: { ...result, image_base64: selectedImageBase64 } });
    } catch (error) {
      setUi(originalUi);
      setInlineError(errorMessage(error, "Не удалось завершить анализ. Фото сохранено в черновике."));
    } finally {
      photoAction.current = false;
    }
  };

  const runAnalyzeText = async (text: string) => {
    const trimmed = text.trim();
    const previousMealData = ui.kind === "text" ? ui.previousMealData : null;
    setInlineError(null);
    if (!trimmed) {
      setUi({ kind: "error", message: "Введите описание блюда." });
      return;
    }
    setUi({
      kind: "busy",
      message: "Анализирую описание…",
    });
    try {
      const sessionOk = await validateSession();
      const token = getAccessToken();
      if (!sessionOk || !token || userId == null || !tokenBelongsToDraft(token, userId)) {
        setUi({ kind: "error", message: "Сессия истекла. Войдите снова." });
        return;
      }
      const payload = previousMealData ? {
        text: textDescription,
        previous_ingredients: previousMealData.ingredients,
        previous_prediction: previousMealData.prediction,
        correction: trimmed,
        correction_history: [...correctionHistory, trimmed],
      } : { text: trimmed };

      // Retry the intent held by this form, even after another tab completed it.
      const prior = pendingText.current;
      const legacyId = prior?.input === trimmed && !prior.operationId
        ? await legacyTextId(token, JSON.stringify(payload)) : null;
      const operationId = textOperationId(trimmed, prior, legacyId);
      if (prior?.operationId !== operationId) {
        const base = previousMealData ?? { ingredients: {}, nutrition: null, prediction: null };
        const intent = {
          operationId, input: trimmed, original: previousMealData ? textDescription : undefined, history: correctionHistory,
        };
        if (!saveLocalMealDraft(userId, "text", base, scheduled, Date.now(), intent)) {
          throw new Error("Не удалось сохранить черновик.");
        }
        pendingText.current = intent;
      }
      const raw = await analyzeMealText(token, operationId, payload);
      const parsed = parseAnalyzeResponse(raw);
      if (parsed.status !== "success") {
        setUi({
          kind: "text",
          mode: "standalone",
          hint: parsed.error || "Ошибка анализа текста.",
          previousMealData,
        });
        return;
      }
      const { ingredients, confidence, nutrition, nutrition_complete, prediction, prediction_translated, prediction_language } =
        parsed;
      if (!previousMealData) {
        setTextDescription(trimmed);
      }
      if (previousMealData) {
        setCorrectionHistory((history) => [...history, trimmed]);
      }
      const mealData: MealData = {
        meal_observation: parsed.meal_observation,
        possible_allergen_sources: parsed.possible_allergen_sources,
        allergen_review: parsed.allergen_review,
        ingredients,
        confidence,
        nutrition,
        nutrition_complete,
        source_type: "text",
        telegram_file_id: null,
        prediction,
        prediction_translated,
        prediction_language,
        user_text: trimmed,
      };
      // A late response must not overwrite a newer draft or edits in another tab.
      if (loadLocalMealDraft(userId, "text")?.pendingText?.operationId === operationId) {
        saveLocalMealDraft(userId, "text", mealData, scheduled);
      }
      pendingText.current = undefined;
      setTextDraft("");
      setUi({ kind: "recognition", mealData });
    } catch (err) {
      setUi({
        kind: "text",
        mode: "standalone",
        hint: axios.isAxiosError(err) ? String(err.response?.data?.detail ?? err.message) : "Ошибка сети.",
        previousMealData,
      });
    }
  };

  const quotaLink = (message?: string | null) => message && /лимит (?:распознаваний (?:еды по фото и тексту|фото)|ИИ-запросов) исчерпан/i.test(message) ? (
    <Link to="/subscription?tab=plans" state={{ canGoBack: true }}
      className="inline-flex min-h-11 items-center text-sm font-semibold text-green-800 underline">
      Сравнить тарифы
    </Link>
  ) : null;

  const restoreDraft = async (draft: PhotoMealDraft) => {
    const base64 = await fileToBase64(draft.image);
    setActiveDraft(draft);
    setSelectedImageBase64(base64);
    setPhotoComment(draft.comment);
    setScheduled(draft.scheduled);
    setTextDraft(draft.pendingAnalysis?.correction ?? "");
    setInlineError(null);
    if (!draft.result) {
      setUi({ kind: "photo_preview" });
      return;
    }
    const recovery = !draft.pendingSave && !draft.pendingAnalysis ? loadLocalMealDraft(draft.userId, `photo:${draft.id}`) : null;
    const mealData = { ...draft.result, ...recovery?.data, image_base64: base64 };
    if (recovery?.scheduled) setScheduled(recovery.scheduled);
    if (draft.pendingSave || recovery) {
      setUi({ kind: "confirm", mealData });
    } else if (draft.pendingAnalysis?.correction) {
      setUi({ kind: "text", mode: "after_photo", previousMealData: mealData });
    } else {
      setUi({ kind: "recognition", mealData });
    }
  };

  const openDraft = async (draft: PhotoMealDraft) => {
    if (photoAction.current) return;
    photoAction.current = true;
    setUi({ kind: "busy", message: "Открываю черновик…" });
    try {
      await restoreDraft(draft);
    } catch {
      setUi({ kind: "error", message: "Не удалось прочитать фото из черновика." });
    } finally {
      photoAction.current = false;
    }
  };

  const onImageSelected = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || userId === undefined || photoAction.current) return;
    const now = new Date();
    photoAction.current = true;
    setUi({ kind: "busy", message: "Сохраняю фото на устройстве…" });
    try {
      const draft = await addPhotoDraft({
        id: crypto.randomUUID(),
        userId,
        image: file,
        capturedAt: now.getTime(),
        scheduled: scheduled ?? captureTimeInDiaryZone(now, user?.timezone),
        comment: "",
        corrections: [],
        revision: 0,
      });
      await restoreDraft(draft);
    } catch {
      setUi({ kind: "error", message: "Не удалось открыть локальный черновик. Проверьте доступное место и попробуйте снова." });
    } finally {
      photoAction.current = false;
    }
  };

  const discardDraft = async (draft: PhotoMealDraft) => {
    try {
      await removePhotoDraft(draft);
      removeLocalMealDraft(draft.userId, `photo:${draft.id}`);
      setDrafts((rows) => rows.filter((row) => row.id !== draft.id));
    } catch (error) {
      setDraftListError(errorMessage(error, "Не удалось удалить черновик."));
    }
  };

  const confirmSave = async () => {
    if (ui.kind !== "confirm" || photoAction.current) return;
    let draft = activeDraft;
    const mealData = ui.mealData;
    const selectedTime = draft?.pendingSave ? draft.scheduled : scheduled;
    const scheduleError = selectedTime ? validateScheduled(selectedTime, tomorrowYmd) : null;
    if (scheduleError && !draft?.pendingSave) {
      setInlineError(scheduleError);
      return;
    }

    photoAction.current = true;
    setInlineError(null);
    setUi({ kind: "busy", message: "Сохраняю в дневник…" });
    try {
      if (draft && !draft.pendingSave) {
        draft = await updatePhotoDraft(draft, {
          scheduled: selectedTime ?? draft.scheduled,
          result: withoutPhoto(mealData),
          pendingSave: true,
        });
        setActiveDraft(draft);
      }
      let token;
      if (draft) {
        token = await accessTokenForDraft(draft);
      } else {
        const ok = await validateSession();
        token = getAccessToken();
        if (!ok || !token) throw new Error("Сессия истекла.");
      }
      const result = draft?.result ?? mealData;
      await saveMyMealToDiary(token, {
        ingredients: result.ingredients,
        source_type: result.source_type,
        telegram_file_id: result.telegram_file_id,
        prediction: result.prediction,
        prediction_translated: result.prediction_translated ?? null,
        prediction_language: result.prediction_language ?? null,
        user_text: result.user_text ?? undefined,
        image_base64: mealData.image_base64 ?? undefined,
        photo_draft_id: draft?.id,
        meal_local_datetime: selectedTime ? toMealLocalDatetime(selectedTime) : undefined,
      });
      if (draft) await removePhotoDraft(draft);
      if (userId != null) removeLocalMealDraft(userId, draft ? `photo:${draft.id}` : "text");
      reset();
      onMealSaved?.();
      onClose();
    } catch (error) {
      setUi({ kind: "confirm", mealData });
      setInlineError(errorMessage(error, "Не удалось сохранить. Попробуйте ещё раз."));
    } finally {
      photoAction.current = false;
    }
  };

  if (!open) return null;

  const token = getAccessToken();

  return (
    <>
    <div
      className="fixed inset-0 z-[100] flex items-end justify-center bg-black/45 p-4 sm:items-center"
      role="presentation"
      onMouseDown={(ev) => {
        if (ev.target === ev.currentTarget) closeModal();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-meal-title"
        className="flex max-h-[min(92vh,720px)] w-full max-w-lg flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h2 id="add-meal-title" className="text-lg font-semibold text-slate-900">
            Добавить прием пищи
          </h2>
          <button
            type="button"
            onClick={closeModal}
            disabled={ui.kind === "busy" && photoAction.current}
            className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-100"
            aria-label="Закрыть"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
          {ui.kind === "menu" ? (
            <div className="space-y-4">
              {scheduleBlock}
              {draftListError ? <p role="alert" className="text-sm text-red-800">{draftListError}</p> : null}
              {textRecovery && userId != null && (
                <section className="space-y-2 rounded-xl border border-slate-200 p-3" aria-label="Черновик блюда">
                  <p className="text-sm font-semibold">Незавершённое блюдо сохранено на устройстве</p>
                  <div className="flex gap-3 text-sm">
                    <button type="button" className="font-semibold text-green-700" onClick={() => {
                      const data: MealData = { ...textRecovery.data, source_type: "text", confidence: textRecovery.data.confidence ?? null, telegram_file_id: null };
                      setScheduled(textRecovery.scheduled);
                      const pending = textRecovery.pendingText;
                      pendingText.current = pending;
                      if (pending) {
                        setTextDraft(pending.input);
                        setTextDescription(pending.original ?? "");
                        setCorrectionHistory(pending.history);
                        setUi({ kind: "text", mode: "standalone", previousMealData: pending.original ? data : null });
                      } else setUi({ kind: "confirm", mealData: data });
                    }}>Продолжить черновик</button>
                    <button type="button" onClick={() => { removeLocalMealDraft(userId, "text"); setTextRecovery(null); }}>Удалить черновик</button>
                  </div>
                </section>
              )}
              {drafts.length > 0 ? (
                <section className="space-y-2 rounded-xl border border-slate-200 p-3" aria-label="Черновики фото">
                  <h3 className="text-sm font-semibold">Черновики фото</h3>
                  {drafts.map((draft) => (
                    <div key={draft.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                      <span>{draft.scheduled.date.split("-").reverse().join(".")} · {draft.scheduled.time}</span>
                      <div className="flex items-center gap-3">
                        <button type="button" className="font-semibold text-green-700" onClick={() => void openDraft(draft)}>
                          Продолжить
                        </button>
                        <button type="button" className="text-slate-600" onClick={() => void discardDraft(draft)}>
                          Удалить
                        </button>
                      </div>
                    </div>
                  ))}
                </section>
              ) : null}
              <p className="text-center text-sm text-slate-600">
                Сфотографируйте еду, загрузите снимок или опишите блюдо текстом
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  onClick={() => cameraRef.current?.click()}
                  className="flex flex-1 items-center justify-center gap-2 rounded-xl border border-green-600 bg-green-600 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-green-700"
                >
                  <Camera className="h-5 w-5 shrink-0" aria-hidden />
                  Сфотографировать
                </button>
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  className="flex flex-1 items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-green-200 hover:bg-green-50/50"
                >
                  <FileUp className="h-5 w-5 shrink-0" aria-hidden />
                  Загрузить файл
                </button>
              </div>
              <button
                type="button"
                onClick={() => {
                  pendingText.current = undefined;
                  setTextDraft("");
                  setTextDescription("");
                  setCorrectionHistory([]);
                  setInlineError(null);
                  setScheduled(current => current ?? captureTimeInDiaryZone(new Date(), user?.timezone));
                  setUi({ kind: "text", mode: "standalone" });
                }}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-100"
              >
                <PenLine className="h-5 w-5 shrink-0" aria-hidden />
                Написать текстом
              </button>
              <button
                type="button"
                disabled={!user?.additives_enabled}
                onClick={() => setTakeAdditiveOpen(true)}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
              >
                <Pill className="h-5 w-5 shrink-0" aria-hidden />
                {user?.additives_enabled ? "Принять добавку" : "Добавки · требуется опция"}
              </button>
              <WaterButton
                saving={waterSaving}
                className="w-full"
                onRecord={(amountMl) => void (async () => {
                  const sessionOk = await validateSession();
                  const token = getAccessToken();
                  if (!sessionOk || !token) {
                    setUi({ kind: "error", message: "Сессия истекла. Войдите снова." });
                    return;
                  }
                  setWaterSaving(true);
                  try {
                    const now = new Date();
                    const timeLocal = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
                    await recordWaterIntake(token, {
                      amount_ml: amountMl,
                      intake_local_date: mealLocalDate ?? undefined,
                      intake_local_time: timeLocal,
                    });
                    onMealSaved?.();
                    onClose();
                  } catch (err) {
                    setUi({
                      kind: "error",
                      message: err instanceof Error ? err.message : "Не удалось записать воду.",
                    });
                  } finally {
                    setWaterSaving(false);
                  }
                })()}
              />
              <input
                ref={cameraRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/*"
                capture="environment"
                className="sr-only"
                onChange={(event) => void onImageSelected(event)}
              />
              <input
                ref={fileRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/*"
                className="sr-only"
                onChange={(event) => void onImageSelected(event)}
              />
            </div>
          ) : null}

          {ui.kind === "photo_preview" ? (
            <div className="space-y-4">
              {scheduleBlock}
              <MealPhotoPreview imageBase64={selectedImageBase64} />
              <p className="text-sm text-slate-600">Фото сохранено на устройстве.</p>
              {inlineError ? (
                <p className="rounded-xl border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-800">{inlineError}</p>
              ) : null}
              {quotaLink(inlineError)}
              <label className="block text-sm font-medium text-slate-700">Комментарий (необязательно)</label>
              <textarea
                value={photoComment}
                onChange={(e) => setPhotoComment(e.target.value)}
                readOnly={Boolean(activeDraft?.pendingAnalysis)}
                rows={4}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-base outline-none ring-green-100 focus:border-green-600 focus:ring-2 sm:text-sm"
                placeholder="Например: это цикорий, не кофе; салат с йогуртовой заправкой; мясо без масла"
              />
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  onClick={reset}
                  className="flex-1 rounded-xl border border-slate-200 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                >
                  Назад
                </button>
                <button
                  type="button"
                  onClick={() => void runPhotoAnalysis()}
                  disabled={!selectedImageBase64}
                  className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {activeDraft?.pendingAnalysis ? "Повторить анализ" : "Анализировать"}
                </button>
              </div>
            </div>
          ) : null}

          {ui.kind === "busy" ? (
            <div className="flex flex-col items-center justify-center gap-3 py-12 text-slate-600">
              <Loader2 className="h-10 w-10 animate-spin text-green-600" aria-hidden />
              <p className="text-sm font-medium">{ui.message}</p>
            </div>
          ) : null}

          {ui.kind === "recognition" ? (
            <div className="space-y-4">
              {scheduleBlock}
              <MealPredictionConfirmStep
                localTime={scheduled ? toMealLocalDatetime(scheduled) : undefined}
                mealData={ui.mealData}
                onConfirm={() => beginConfirmation(ui.mealData)}
                onCorrection={() => {
                  pendingText.current = undefined;
                  setTextDraft("");
                  setInlineError(null);
                  setUi({
                    kind: "text",
                    mode: ui.mealData.image_base64 ? "after_photo" : "standalone",
                    hint: ui.mealData.image_base64 ? undefined : "Опиши, что нужно исправить в составе блюда.",
                    previousMealData: ui.mealData,
                  });
                }}
              />
            </div>
          ) : null}

          {ui.kind === "text" ? (
            <div className="space-y-3">
              {scheduleBlock}
              {ui.hint ? <p className="text-sm text-slate-600">{ui.hint}</p> : null}
              {quotaLink(ui.hint)}
              {inlineError ? (
                <p className="rounded-xl border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-800">{inlineError}</p>
              ) : null}
              {quotaLink(inlineError)}
              {ui.previousMealData ? (
                <MealCorrectionStep
                  imageBase64={ui.previousMealData.image_base64}
                  value={textDraft}
                  onChange={setTextDraft}
                  isAnalyzing={false}
                  retryPending={Boolean(activeDraft?.pendingAnalysis?.correction)}
                  placeholder={
                    ui.mode === "after_photo"
                      ? "Что исправить в распознавании фото?\nНапример: это цикорий, не кофе; заправка йогуртовая, не майонез"
                      : undefined
                  }
                  onBack={() => {
                    if (activeDraft?.pendingAnalysis) {
                      reset();
                      return;
                    }
                    setInlineError(null);
                    setTextDraft("");
                    setUi({ kind: "recognition", mealData: ui.previousMealData as MealData });
                  }}
                  onAnalyze={() =>
                    ui.mode === "after_photo" && ui.previousMealData
                      ? void runPhotoAnalysis(textDraft)
                      : void runAnalyzeText(textDraft)
                  }
                />
              ) : (
                <>
                  <label className="block text-sm font-medium text-slate-700">Описание блюда</label>
                  <textarea
                    value={textDraft}
                    onChange={(e) => setTextDraft(e.target.value)}
                    rows={5}
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-base outline-none ring-green-100 focus:border-green-600 focus:ring-2 sm:text-sm"
                    placeholder="Например: гречка с курицей 300 г, салат из огурцов 150 г"
                  />
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <button
                      type="button"
                      onClick={() => void runAnalyzeText(textDraft)}
                      disabled={!textDraft.trim()}
                      className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Анализировать
                    </button>
                    <button
                      type="button"
                      onClick={reset}
                      className="flex-1 rounded-xl border border-slate-200 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                    >
                      Назад
                    </button>
                  </div>
                </>
              )}
            </div>
          ) : null}

          {ui.kind === "confirm" && activeDraft?.pendingSave ? (
            <div className="space-y-4">
              <MealPhotoPreview imageBase64={selectedImageBase64} />
              <p className="text-sm text-slate-600">Запись за {activeDraft.scheduled.date} в {activeDraft.scheduled.time}.</p>
              {inlineError ? <p role="alert" className="text-sm text-red-800">{inlineError}</p> : null}
              <button
                type="button"
                onClick={() => void confirmSave()}
                className="w-full rounded-xl bg-green-600 py-3 text-sm font-semibold text-white hover:bg-green-700"
              >
                Повторить запись в дневник
              </button>
            </div>
          ) : null}

          {ui.kind === "confirm" && !activeDraft?.pendingSave ? (
            <div className="space-y-4">
              {scheduleBlock}
              {inlineError ? <p role="alert" className="text-sm text-red-800">{inlineError}</p> : null}
            <MealCompositionForm
              mealData={ui.mealData}
              localTime={scheduled ? toMealLocalDatetime(scheduled) : undefined}
              accessToken={getAccessToken() ?? undefined}
              onMealDataChange={(comp: MealCompositionState) => {
                const next = { ...ui.mealData, ...comp };
                persistComposition(next);
                setUi({ kind: "confirm", mealData: next });
              }}
              savePrompt="Записать прием пищи в дневник?"
              primaryLabel="Да, записать"
              primaryDisabled={!Object.keys(ui.mealData.ingredients).length}
              secondaryLabel="Отмена"
              onPrimary={() => void confirmSave()}
              onSecondary={() => {
                if (userId != null) removeLocalMealDraft(userId, activeDraft ? `photo:${activeDraft.id}` : "text");
                reset();
                onClose();
              }}
            />
            </div>
          ) : null}


          {ui.kind === "error" ? (
            <div className="space-y-4">
              <p className="rounded-xl border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-800">{ui.message}</p>
              <button
                type="button"
                onClick={reset}
                className="w-full rounded-xl bg-slate-100 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-200"
              >
                Начать сначала
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>

    {token ? (
      <TakeAdditiveModal
        open={takeAdditiveOpen}
        accessToken={token}
        dateYmd={mealLocalDate ?? null}
        onClose={() => setTakeAdditiveOpen(false)}
        onSaved={() => {
          onMealSaved?.();
          onClose();
        }}
      />
    ) : null}
    </>
  );
}
