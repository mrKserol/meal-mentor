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

export interface LocalMealDraft {
  pendingText?: PendingText;
  data: StoredComposition;
  scheduled: ScheduledLocal | null;
}

const PREFIX = "mealmentor:composition-draft:v1:";
const MAX_AGE_MS = 24 * 60 * 60 * 1000;
const accountPrefix = (userId: number) => `${PREFIX}${userId}:`;
const storageKey = (userId: number, key: string) => `${accountPrefix(userId)}${key}`;

export function saveLocalMealDraft(userId: number, key: string, data: MealCompositionState & Partial<DraftMealData>, scheduled: ScheduledLocal | null = null, now = Date.now(), pendingText?: PendingText): boolean {
  // Persist only the editable composition, never the source image, URL or authentication tokens.
  const composition: StoredComposition = {
    possible_allergen_sources: data.possible_allergen_sources,
    ingredients: data.ingredients, nutrition: data.nutrition, nutrition_complete: data.nutrition_complete,
    prediction: data.prediction, prediction_translated: data.prediction_translated, prediction_language: data.prediction_language,
    source_type: data.source_type, telegram_file_id: data.telegram_file_id, confidence: data.confidence, user_text: data.user_text,
  };
  try {
    localStorage.setItem(storageKey(userId, key), JSON.stringify({ userId, key, savedAt: now, data: composition, scheduled, pendingText }));
    return true;
  } catch { return false; }
}

export function loadLocalMealDraft(userId: number, key: string, now = Date.now()): LocalMealDraft | null {
  try {
    const raw = localStorage.getItem(storageKey(userId, key));
    if (!raw) return null;
    const draft = JSON.parse(raw);
    if (draft.userId !== userId || draft.key !== key || !Number.isFinite(draft.savedAt)
        || now - draft.savedAt > MAX_AGE_MS || !draft.data?.ingredients || typeof draft.data.ingredients !== "object") {
      removeLocalMealDraft(userId, key);
      return null;
    }
    return { data: draft.data, scheduled: draft.scheduled ?? null, pendingText: draft.pendingText };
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
