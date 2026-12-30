import type { MealSavePayload } from "../api/mealsApi";
import type { MealCompositionState } from "./mealFlow";
import type { DraftMealData, ScheduledLocal } from "./photoMealDrafts";

export type StoredComposition = Omit<MealCompositionState, "image_base64" | "image_url"> &
  Partial<Pick<DraftMealData, "source_type" | "telegram_file_id" | "confidence" | "user_text">>;

export type PendingText = { operationId?: string; input: string; original?: string; history: string[] };

// Only an open form or its explicitly restored draft may supply a retry ID.
export function textOperationId(input: string, pending?: PendingText, legacyId?: string | null): string {
  if (pending?.input === input) return pending.operationId ?? legacyId ?? crypto.randomUUID();
  return crypto.randomUUID();
}

export type PendingSave = MealSavePayload & { save_operation_id: string };

export interface LocalMealDraft {
  saveOperationId?: string;
  pendingSave?: PendingSave;
  pendingText?: PendingText;
  data: StoredComposition;
  scheduled: ScheduledLocal | null;
}

const PREFIX = "mealmentor:composition-draft:v1:";
const MAX_AGE_MS = 24 * 60 * 60 * 1000;
const accountPrefix = (userId: number) => `${PREFIX}${userId}:`;
const storageKey = (userId: number, key: string) => `${accountPrefix(userId)}${key}`;

export function saveLocalMealDraft(
  userId: number, key: string, data: MealCompositionState & Partial<DraftMealData>,
  scheduled: ScheduledLocal | null = null, now = Date.now(), pendingText?: PendingText,
  save?: { saveOperationId: string; pendingSave?: PendingSave },
): boolean {
  // Exclude the source image, URL, personal reviews and authentication tokens.
  const composition: StoredComposition = {
    possible_allergen_sources: data.possible_allergen_sources,
    ingredients: data.ingredients, nutrition: data.nutrition, nutrition_complete: data.nutrition_complete,
    prediction: data.prediction, prediction_translated: data.prediction_translated, prediction_language: data.prediction_language,
    source_type: data.source_type, telegram_file_id: data.telegram_file_id, confidence: data.confidence, user_text: data.user_text,
  };
  try {
    localStorage.setItem(storageKey(userId, key), JSON.stringify({ userId, key, savedAt: now, data: composition, scheduled, pendingText, ...save }));
    return true;
  } catch { return false; }
}

export function loadLocalMealDraft(userId: number, key: string, now = Date.now()): LocalMealDraft | null {
  try {
    const raw = localStorage.getItem(storageKey(userId, key));
    if (!raw) return null;
    const draft = JSON.parse(raw);
    if (draft.userId !== userId || draft.key !== key || !Number.isFinite(draft.savedAt)
        || (!draft.pendingSave && now - draft.savedAt > MAX_AGE_MS) || !draft.data?.ingredients || typeof draft.data.ingredients !== "object") {
      removeLocalMealDraft(userId, key);
      return null;
    }
    return { data: draft.data, scheduled: draft.scheduled ?? null, pendingText: draft.pendingText,
      saveOperationId: draft.saveOperationId, pendingSave: draft.pendingSave };
  } catch { return null; }
}

export function removeLocalMealDraft(userId: number, key: string): void {
  try { localStorage.removeItem(storageKey(userId, key)); } catch { /* storage unavailable */ }
}

export function clearLocalMealDrafts(userId: number): void {
  try {
    const prefix = accountPrefix(userId);
    const keys = Array.from({length: localStorage.length}, (_, index) => localStorage.key(index));
    for (const key of keys) if (key?.startsWith(prefix)) localStorage.removeItem(key);
  } catch { /* storage unavailable */ }
}

// Serialize read/modify/write across tabs. Never hold a lock during a network call.
async function withDraftLock<T>(userId: number, key: string, action: () => T): Promise<T> {
  if (typeof navigator !== "undefined" && navigator.locks) {
    return navigator.locks.request(storageKey(userId, key), async () => action());
  }
  return action();
}

const changed = "Черновик изменился в другой вкладке. Откройте его заново.";
const unavailable = "Не удалось сохранить черновик на устройстве. Проверьте свободное место.";

export function openSaveDraft(userId: number, key: string) {
  return withDraftLock(userId, key, () => {
    const draft = loadLocalMealDraft(userId, key);
    if (draft?.pendingSave && (!draft.saveOperationId || draft.pendingSave.save_operation_id !== draft.saveOperationId)) {
      throw new Error("Повреждён идентификатор записи. Проверьте дневник перед удалением черновика.");
    }
    if (!draft || draft.saveOperationId) return draft;
    // Upgrade a pre-R1 draft once, before two editors can claim different IDs.
    const saveOperationId = crypto.randomUUID();
    if (!saveLocalMealDraft(userId, key, draft.data, draft.scheduled, Date.now(), draft.pendingText,
      { saveOperationId, pendingSave: draft.pendingSave })) throw new Error(unavailable);
    return { ...draft, saveOperationId };
  });
}

export function writeSaveDraft(
  userId: number, key: string, saveOperationId: string, data: StoredComposition, scheduled: ScheduledLocal | null,
  options: { pendingText?: PendingText; replace?: boolean; freeze?: boolean; completedAnalysis?: string } = {},
) {
  return withDraftLock(userId, key, () => {
    const current = loadLocalMealDraft(userId, key);
    if (options.completedAnalysis && current?.pendingText?.operationId !== options.completedAnalysis) return;
    if (current && current.saveOperationId !== saveOperationId && !options.replace) throw new Error(changed);

    // Keep the exact JSON sent to Axios, detached from subsequent editor mutations.
    const payload: PendingSave | undefined = options.freeze ? {
      save_operation_id: saveOperationId,
      ingredients: data.ingredients,
      source_type: "text",
      telegram_file_id: data.telegram_file_id ?? null,
      prediction: data.prediction,
      prediction_translated: data.prediction_translated ?? null,
      prediction_language: data.prediction_language ?? null,
      user_text: data.user_text ?? undefined,
      meal_local_datetime: scheduled ? `${scheduled.date}T${scheduled.time}` : undefined,
    } : undefined;
    const pendingSave: PendingSave | undefined = payload && JSON.parse(JSON.stringify(payload));
    if (current?.pendingSave) {
      if (JSON.stringify(current.pendingSave) !== JSON.stringify(pendingSave)) {
        throw new Error("Сохранение уже начато. Откройте черновик и повторите исходную запись.");
      }
      return current.pendingSave;
    }
    if (!saveLocalMealDraft(userId, key, data, scheduled, Date.now(), options.pendingText,
      { saveOperationId, pendingSave })) throw new Error(unavailable);
    return pendingSave;
  });
}

export function finishSaveDraft(userId: number, key: string, saveOperationId?: string, pendingSave?: PendingSave) {
  return withDraftLock(userId, key, () => {
    const current = loadLocalMealDraft(userId, key);
    if (!current || current.saveOperationId !== saveOperationId) return;
    // A tab cancelling an editable draft hasn't seen another tab's pending save.
    if (JSON.stringify(current.pendingSave) === JSON.stringify(pendingSave)) removeLocalMealDraft(userId, key);
  });
}
