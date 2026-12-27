import { useCallback, useEffect, useRef, useState } from "react";
import { CircleMinus, Minus, Plus } from "lucide-react";

import { recalculateMealNutrition, resolveIngredientName } from "../../api/mealsApi";
import {
  formatMealNutrient,
  ingredientDisplayName,
  ingredientGramsLabel,
  mealDisplayPrediction,
  parseAnalyzeResponse,
  setIngredientGrams,
  type IngredientEntry,
  type MealCompositionState,
} from "../../utils/mealFlow";
import { EditableMealTitle } from "./EditableMealTitle";
import { MealPhotoPreview } from "./MealPhotoPreview";

function parseIngredientName(input: string): { name: string; grams: number } | null {
  const trimmed = input.trim();
  if (!trimmed) return null;

  const withWeight = trimmed.match(/^(.+?)\s+(\d+(?:[.,]\d+)?)$/);
  if (withWeight) {
    const name = withWeight[1].trim();
    const grams = Math.round(Number(withWeight[2].replace(",", ".")));
    if (!name || !Number.isFinite(grams) || grams < 0) return null;
    return { name, grams };
  }

  return { name: trimmed, grams: 0 };
}

type MealCompositionFormProps = {
  mealData: MealCompositionState;
  onMealDataChange: (data: MealCompositionState) => void;
  savePrompt: string;
  primaryLabel: string;
  secondaryLabel: string;
  onPrimary: () => void;
  onSecondary: () => void;
  primaryDisabled?: boolean;
  accessToken?: string;
  mealId?: number;
  userLanguage?: string;
};

export function MealCompositionForm({
  mealData,
  onMealDataChange,
  savePrompt,
  primaryLabel,
  secondaryLabel,
  onPrimary,
  onSecondary,
  primaryDisabled,
  accessToken,
  mealId,
  userLanguage = "ru",
}: MealCompositionFormProps) {
  const [showAddIngredient, setShowAddIngredient] = useState(false);
  const [newIngredientText, setNewIngredientText] = useState("");
  const [addIngredientError, setAddIngredientError] = useState<string | null>(null);
  const [recalcError, setRecalcError] = useState<string | null>(null);
  const [recalculating, setRecalculating] = useState(false);
  const [editingName, setEditingName] = useState<string | null>(null);
  const requestId = useRef(0);
  const currentMeal = useRef(mealData);
  currentMeal.current = mealData;
  const addIngredientRef = useRef<HTMLDivElement>(null);

  const recalcNutritionForIngredients = useCallback(
    async (
      nextIngredients: Record<string, IngredientEntry>,
      options?: { onError?: (message: string) => void },
    ) => {
      const id = ++requestId.current;
      setRecalculating(true);
      setRecalcError(null);
      try {
        const savedMeal = mealId && accessToken ? { id: mealId, accessToken } : undefined;
        const raw = await recalculateMealNutrition(nextIngredients, savedMeal);
        if (id !== requestId.current) return false;
        const parsed = parseAnalyzeResponse(raw);
        if (parsed.status !== "success") {
          throw new Error(parsed.error || "Не удалось пересчитать БЖУ.");
        }
        onMealDataChange({
          ...currentMeal.current,
          ingredients: parsed.ingredients,
          nutrition: parsed.nutrition,
          nutrition_complete: parsed.nutrition_complete,
        });
        return true;
      } catch (err) {
        const message = err instanceof Error ? err.message : "Не удалось пересчитать БЖУ.";
        if (id === requestId.current) {
          if (options?.onError) options.onError(message);
          else setRecalcError(message);
        }
        return false;
      } finally {
        if (id === requestId.current) setRecalculating(false);
      }
    },
    [accessToken, mealId, onMealDataChange],
  );

  const recalcCurrentMealNutrition = useCallback(async () => {
    await recalcNutritionForIngredients(mealData.ingredients);
  }, [mealData.ingredients, recalcNutritionForIngredients]);

  const closeAddIngredientPanel = useCallback((clearDraft: boolean) => {
    setShowAddIngredient(false);
    setAddIngredientError(null);
    if (clearDraft) setNewIngredientText("");
  }, []);

  const toggleAddIngredient = () => {
    if (showAddIngredient) {
      closeAddIngredientPanel(!newIngredientText.trim());
    } else {
      setAddIngredientError(null);
      setShowAddIngredient(true);
    }
  };

  useEffect(() => {
    if (!showAddIngredient) return;

    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (addIngredientRef.current?.contains(target)) return;
      closeAddIngredientPanel(!newIngredientText.trim());
    };

    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [showAddIngredient, newIngredientText, closeAddIngredientPanel]);

  const addIngredientFromText = async () => {
    const parsed = parseIngredientName(newIngredientText);
    if (!parsed) {
      setAddIngredientError("Введите название ингредиента");
      return;
    }

    let canonicalName = parsed.name;
    let entry: IngredientEntry = parsed.grams;
    let resolveWarning: string | null = null;

    if (accessToken) {
      try {
        const resolved = await resolveIngredientName(accessToken, {
          name: parsed.name,
          grams: parsed.grams,
        });
        if (resolved.canonical_name) {
          canonicalName = resolved.canonical_name;
        }
        const display = resolved.display_name || parsed.name;
        const state =
          resolved.default_state && resolved.default_state !== "unknown"
            ? resolved.default_state
            : "unknown";
        entry = {
          grams: parsed.grams,
          state,
          name_translated: display,
          name_language: resolved.language || userLanguage,
        };
        if (resolved.source === "input" && (resolved.confidence ?? 0) === 0) {
          resolveWarning =
            "Не удалось сопоставить ингредиент со словарём. Добавлено как есть, нутриенты могут не рассчитаться.";
        }
      } catch {
        entry = parsed.grams;
      }
    }

    const nextIngredients = {
      ...mealData.ingredients,
      [canonicalName]: entry,
    };

    const ok = await recalcNutritionForIngredients(nextIngredients, {
      onError: (message) => setAddIngredientError(message),
    });
    if (!ok) return;

    if (resolveWarning) {
      setAddIngredientError(resolveWarning);
    }
    closeAddIngredientPanel(true);
  };

  return (
    <div className="space-y-4">
      <MealPhotoPreview imageBase64={mealData.image_base64} imageUrl={mealData.image_url} />

      <EditableMealTitle
        value={mealDisplayPrediction(mealData)}
        onChange={(title) =>
          onMealDataChange({
            ...mealData,
            prediction_translated: title || null,
          })
        }
      />

      <p className="text-sm font-semibold text-slate-900">Состав и вес (г):</p>

      <div className="space-y-2">
        {Object.entries(mealData.ingredients).map(([name, entry]) => {
          const structured = typeof entry === "object" ? entry : null;
          const match = structured?.nutrition_match;
          const calories = structured?.nutrients?.calories?.value;
          const grams = structured?.grams ?? Number(ingredientGramsLabel(entry));
          const profileName = (profile: { name_en: string; name_ru: string }) =>
            userLanguage === "en" ? profile.name_en : profile.name_ru || profile.name_en;
          const status = match?.status === "estimated" ? "Оценка"
            : match?.status === "needs_clarification" ? "Уточните продукт"
            : match?.status === "unresolved" ? "Нет данных" : null;
          const selectable = !match?.requires_split && match?.candidates.filter((candidate) =>
            match.group_id == null || candidate.group_id === match.group_id,
          ) || [];
          return (
          <div
            key={name}
            className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          >
            <span className="min-w-0 flex-1 truncate text-sm text-slate-800">
              {match?.profile ? profileName(match.profile) : ingredientDisplayName(name, entry)}
            </span>
            <input
              type="number"
              min={0}
              step={1}
              value={ingredientGramsLabel(entry)}
              aria-label={`Вес, ${name}`}
              onChange={(e) => {
                requestId.current += 1;
                setRecalculating(false);
                onMealDataChange({
                  ...mealData,
                  ingredients: setIngredientGrams(mealData.ingredients, name, Number(e.target.value) || 0),
                });
              }}
              onBlur={() => void recalcCurrentMealNutrition()}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.currentTarget.blur();
              }}
              className="w-24 shrink-0 rounded-lg border border-slate-200 bg-white px-2 py-1 text-right text-base outline-none focus:border-green-600 focus:ring-2 focus:ring-green-100 sm:w-20 sm:text-sm"
            />
            <button
              type="button"
              onClick={() => {
                const nextIngredients = { ...mealData.ingredients };
                delete nextIngredients[name];
                void recalcNutritionForIngredients(nextIngredients);
              }}
              className="rounded-lg p-2 text-red-600 transition hover:bg-red-50"
              aria-label={`Удалить ${ingredientDisplayName(name, entry)}`}
            >
              <CircleMinus className="h-5 w-5" aria-hidden />
            </button>
            {(status || calories != null) && (
              <div className="flex w-full justify-between gap-2 text-xs">
                {status && <span className="font-medium text-amber-900" title={match?.reason}>{status}</span>}
                {calories != null && <span className="ml-auto text-slate-600">{formatMealNutrient(calories)} ккал</span>}
              </div>
            )}
            {selectable.length > 0 && (
              <select
                className="w-full rounded-lg border border-slate-200 bg-white p-2 text-sm"
                aria-label={`Профиль, ${name}`}
                value=""
                onChange={(event) => {
                  const selected_food_id = event.target.value;
                  if (selected_food_id) void recalcNutritionForIngredients({
                    ...mealData.ingredients,
                    [name]: { ...(structured ?? { grams }), selected_food_id },
                  });
                }}
              >
                <option value="">Выбрать продукт</option>
                {selectable.map((candidate) => (
                  <option key={candidate.food_id} value={candidate.food_id}>
                    {profileName(candidate)}
                  </option>
                ))}
              </select>
            )}
            {(match || mealId) && (
              <button type="button" className="text-sm text-green-800 underline" onClick={() => setEditingName(name)}>
                Уточнить название или состояние
              </button>
            )}
            {editingName === name && (
              <form className="flex w-full flex-wrap gap-2" onSubmit={(event) => {
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                const newName = String(data.get("name") ?? "").trim();
                const state = String(data.get("state") ?? "unknown").trim();
                if (!newName || (newName !== name && newName in mealData.ingredients)) return;
                const changed = { ...mealData.ingredients };
                delete changed[name];
                changed[newName] = {
                  grams, state, nutrition_context: structured?.nutrition_context, rematch: true,
                };
                void recalcNutritionForIngredients(changed).then((ok) => { if (ok) setEditingName(null); });
              }}>
                <input name="name" aria-label="Название продукта" defaultValue={name} required
                  className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white p-2 text-sm" />
                <select
                  name="state"
                  aria-label="Состояние продукта"
                  defaultValue={structured?.state ?? "unknown"}
                  className="rounded-lg border border-slate-200 bg-white p-2 text-sm"
                >
                  {Object.entries({
                    unknown: "По названию", raw: "Сырой", dry: "Сухой", boiled: "Варёный",
                    cooked: "Готовый", fried: "Жареный", canned: "Консервированный",
                    baked: "Запечённый", grilled: "На гриле", steamed: "На пару",
                  }).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
                <button type="submit" className="text-sm font-medium text-green-800">Применить</button>
              </form>
            )}
          </div>
          );
        })}
      </div>

      <div ref={addIngredientRef} className="space-y-2">
        <button
          type="button"
          onClick={toggleAddIngredient}
          aria-expanded={showAddIngredient}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
        >
          {showAddIngredient ? <Minus className="h-4 w-4" aria-hidden /> : <Plus className="h-4 w-4" aria-hidden />}
          Добавить ингредиент
        </button>
        {showAddIngredient ? (
          <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <input
              value={newIngredientText}
              onChange={(e) => {
                setNewIngredientText(e.target.value);
                if (addIngredientError) setAddIngredientError(null);
              }}
              placeholder="Например: картофель 150"
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-base outline-none focus:border-green-600 focus:ring-2 focus:ring-green-100 sm:text-sm"
            />
            {addIngredientError ? <p className="text-sm text-red-600">{addIngredientError}</p> : null}
            <button
              type="button"
              onClick={() => void addIngredientFromText()}
              className="rounded-xl bg-green-600 px-4 py-2 text-sm font-semibold text-white hover:bg-green-700"
            >
              Добавить
            </button>
          </div>
        ) : null}
      </div>

      {recalcError && <p role="alert" className="text-sm text-red-600">{recalcError}</p>}
      {mealData.nutrition_complete === false ? (
        <p role="status" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">Итог блюда неполный. Уточните состав или вес.</p>
      ) : mealData.nutrition ? (
        <div className="rounded-xl bg-slate-50 p-3 text-sm text-slate-800">
          <p className="font-semibold">КБЖУ</p>
          <p>
            Калории: {formatMealNutrient(mealData.nutrition.calories)} ккал | Б: {formatMealNutrient(mealData.nutrition.proteins)} г | Ж:{" "}
            {formatMealNutrient(mealData.nutrition.fats)} г | У: {formatMealNutrient(mealData.nutrition.carbohydrates)} г
          </p>
        </div>
      ) : null}

      <p className="text-sm font-medium text-slate-700">{savePrompt}</p>

      <div className="flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={onPrimary}
          disabled={primaryDisabled || recalculating}
          className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:opacity-50"
        >
          {primaryLabel}
        </button>
        <button
          type="button"
          onClick={onSecondary}
          className="flex-1 rounded-xl border border-slate-200 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
        >
          {secondaryLabel}
        </button>
      </div>
    </div>
  );
}
