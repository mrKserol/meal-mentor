import { Dialog } from "../ui/Dialog";
import { useCallback, useEffect, useState } from "react";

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
    <Dialog open={open} dismissOnBackdrop onClose={onClose} className="meal-sheet" busy={saving} title="Изменить блюдо">
        <div className="meal-body">
          {restored && <p role="status" className="mb-3 rounded-lg bg-mm-soft p-2 text-sm text-mm-accent">Несохранённые изменения восстановлены.</p>}
          {draftWarning && <p role="status" className="mb-3 text-sm text-mm-warning">Не удалось сохранить черновик на устройстве. Не закрывайте страницу до записи блюда.</p>}
          {error ? <p role="alert" className="meal-error mb-3">{error}</p> : null}
          <MealCompositionForm
            userLanguage={user?.language}
            mealData={mealData}
            mealId={meal.id}
            onMealDataChange={handleMealDataChange}
            accessToken={accessToken}
            savePrompt="Сохранить изменения в приеме пищи?"
            primaryLabel={saving ? "Сохраняю…" : "Сохранить изменения"}
            secondaryLabel="Отмена"
            onPrimary={() => void handleSave()}
            onSecondary={discardAndClose}
            primaryDisabled={saving}
          />
        </div>
    </Dialog>
  );
}
