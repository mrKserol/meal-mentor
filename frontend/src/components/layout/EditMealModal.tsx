import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";

import { updateMyMeal } from "../../api/diaryApi";
import { useAuth } from "../../hooks/useAuth";
import { loadLocalMealDraft, removeLocalMealDraft, saveLocalMealDraft } from "../../utils/localMealDrafts";
import { MealCompositionForm } from "../meals/MealCompositionForm";
import { webMealRowToComposition, type MealCompositionState } from "../../utils/mealFlow";
import type { WebMealDayRow } from "../../types/mealsDay";

type EditMealModalProps = {
  open: boolean;
  meal: WebMealDayRow | null;
  accessToken: string;
  onClose: () => void;
  onSaved?: () => void;
};

export function EditMealModal({ open, meal, accessToken, onClose, onSaved }: EditMealModalProps) {
  const { user } = useAuth();
  const userId = user?.id;
  const [restored, setRestored] = useState(false);
  const [draftWarning, setDraftWarning] = useState(false);
  const [mealData, setMealData] = useState<MealCompositionState | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open && meal) {
      const original = webMealRowToComposition(meal);
      const draft = userId == null ? null : loadLocalMealDraft(userId, `edit:${meal.id}`);
      setMealData(draft ? { ...original, ...draft.data } : original);
      setRestored(Boolean(draft));
      setDraftWarning(false);
      setError(null);
    }
    if (!open) {
      setMealData(null);
      setSaving(false);
      setError(null);
    }
  }, [open, meal, userId]);

  const handleMealDataChange = useCallback((data: MealCompositionState) => {
    setMealData(data);
    if (userId != null && meal && !saveLocalMealDraft(userId, `edit:${meal.id}`, data)) setDraftWarning(true);
  }, [userId, meal]);

  const discardAndClose = useCallback(() => {
    if (userId != null && meal) removeLocalMealDraft(userId, `edit:${meal.id}`);
    onClose();
  }, [userId, meal, onClose]);

  const handleSave = useCallback(async () => {
    if (!meal || !mealData) return;
    if (!Object.keys(mealData.ingredients).length) {
      setError("Добавьте хотя бы один ингредиент.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await updateMyMeal(accessToken, meal.id, {
        ingredients: mealData.ingredients,
        prediction: mealData.prediction,
        prediction_translated: mealData.prediction_translated ?? null,
        prediction_language: mealData.prediction_language ?? null,
      });
      if (userId != null) removeLocalMealDraft(userId, `edit:${meal.id}`);
      onSaved?.();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось сохранить изменения.");
    } finally {
      setSaving(false);
    }
  }, [meal, mealData, accessToken, onClose, onSaved, userId]);

  if (!open || !meal || !mealData) return null;

  return (
    <div
      className="fixed inset-0 z-[110] flex items-end justify-center bg-black/45 p-4 sm:items-center"
      role="presentation"
      onMouseDown={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="edit-meal-title"
        className="flex max-h-[min(92vh,720px)] w-full max-w-lg flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h2 id="edit-meal-title" className="text-lg font-semibold text-slate-900">
            Изменение приема пищи
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-100"
            aria-label="Закрыть"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
          {restored && <p role="status" className="mb-3 rounded-lg bg-green-50 p-2 text-sm text-green-900">Несохранённые изменения восстановлены.</p>}
          {draftWarning && <p role="status" className="mb-3 text-sm text-amber-900">Не удалось сохранить черновик на устройстве. Не закрывайте страницу до записи блюда.</p>}
          {error ? <p className="mb-3 text-sm text-red-600">{error}</p> : null}
          <MealCompositionForm
            mealData={mealData}
            mealId={meal.id}
            onMealDataChange={handleMealDataChange}
            accessToken={accessToken}
            savePrompt="Сохранить изменения в приеме пищи?"
            primaryLabel={saving ? "Сохраняю…" : "Да, сохранить"}
            secondaryLabel="Отмена"
            onPrimary={() => void handleSave()}
            onSecondary={discardAndClose}
            primaryDisabled={saving}
          />
        </div>
      </div>
    </div>
  );
}
