import { useCallback, useRef, useState } from "react";
import { CircleMinus, Plus } from "lucide-react";

import { recalculateMealNutrition, resolveIngredientName, estimatePersonalFood, createPersonalFood, type PersonalFoodMacros, type NutritionProductOption } from "../../api/mealsApi";
import {
  formatMealNutrient,
  formatMealCalories,
  ingredientDisplayName,
  ingredientGramsLabel,
  removedIngredients,
  knownIngredientCalories,
  mealDisplayPrediction,
  parseAnalyzeResponse,
  replaceIngredientInPlace,
  setIngredientGrams,
  type IngredientEntry,
  type MealCompositionState,
} from "../../utils/mealFlow";
import { EditableMealTitle } from "./EditableMealTitle";
import { MealGuidance, type GuidancePreview } from "./MealGuidance";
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

const MACRO_FIELDS = [
  ["calories", "Калории, ккал"], ["proteins", "Белки, г"], ["fats", "Жиры, г"], ["carbohydrates", "Углеводы, г"],
] as const;
type PersonalForm = { values: Record<keyof PersonalFoodMacros, string>; estimateToken?: string };
const emptyPersonalForm = (): PersonalForm => ({ values: { calories: "", proteins: "", fats: "", carbohydrates: "" } });

type ProductPickerState = { key: string | null; query: string; grams: number; currentFoodId?: string; state?: string };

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
  localTime?: string;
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
  localTime,
  userLanguage = "ru",
}: MealCompositionFormProps) {
  const [confirmIncompleteFor, setConfirmIncompleteFor] = useState<MealCompositionState["ingredients"] | null>(null);
  const incomplete = mealData.nutrition_complete === false;
  const partial = incomplete ? knownIngredientCalories(mealData.ingredients) : null;
  const confirmingIncomplete = incomplete && confirmIncompleteFor === mealData.ingredients;
  const [picker, setPicker] = useState<ProductPickerState | null>(null);
  const [expandedEstimate, setExpandedEstimate] = useState<string | null>(null);
  const [productOptions, setProductOptions] = useState<NutritionProductOption[] | null>(null);
  const [personalForm, setPersonalForm] = useState<PersonalForm | null>(null);
  const [personalBusy, setPersonalBusy] = useState(false);
  const personalInFlight = useRef(false);
  const [pickerError, setPickerError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const lookupId = useRef(0);
  const [recalcError, setRecalcError] = useState<string | null>(null);
  const [recalculating, setRecalculating] = useState(false);
  const requestId = useRef(0);
  const [preview, setPreview] = useState<GuidancePreview>();
  const currentMeal = useRef(mealData);
  currentMeal.current = mealData;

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
        const raw = await recalculateMealNutrition(nextIngredients, savedMeal, accessToken, currentMeal.current.possible_allergen_sources,
          localTime, undefined, currentMeal.current.confidence, removedIngredients(currentMeal.current.ingredients, nextIngredients));
        if (id !== requestId.current) return false;
        const parsed = parseAnalyzeResponse(raw);
        if (parsed.status !== "success") {
          throw new Error(parsed.error || "Не удалось пересчитать БЖУ.");
        }
        setPreview({ ingredients: parsed.ingredients, localTime, raw });
        onMealDataChange({
          ...currentMeal.current,
          meal_observation: undefined,
          possible_allergen_sources: parsed.possible_allergen_sources,
          allergen_review: parsed.allergen_review,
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
    [accessToken, mealId, localTime, onMealDataChange],
  );

  const recalcCurrentMealNutrition = useCallback(async () => {
    await recalcNutritionForIngredients(mealData.ingredients);
  }, [mealData.ingredients, recalcNutritionForIngredients]);

  const openPicker = (key: string | null, query = "", grams = 0, currentFoodId?: string, state?: string, autoFind = false) => {
    lookupId.current += 1;
    setProductOptions(null);
    setPersonalForm(null);
    setPickerError(null);
    setSearching(false);
    const target = { key, query, grams, currentFoodId, state };
    setPicker(target);
    if ((currentFoodId || autoFind) && accessToken) void findProducts(target);
  };

  const applyProduct = async (name: string, entry: IngredientEntry) => {
    if (!picker) return;
    const next = replaceIngredientInPlace(currentMeal.current.ingredients, picker.key, name, entry);
    if (!next) {
      setPickerError("Этот вариант уже есть в составе или строка была изменена.");
      return;
    }
    setExpandedEstimate(null);
    const id = lookupId.current;
    const ok = await recalcNutritionForIngredients(next, { onError: setPickerError });
    if (ok && id === lookupId.current) setPicker(null);
  };

  const findProducts = async (target = picker) => {
    if (!target) return;
    const parsed = target.key === null ? parseIngredientName(target.query)
      : { name: target.query.trim(), grams: target.grams };
    if (!parsed?.name) {
      setPickerError("Введите название ингредиента.");
      return;
    }
    const id = ++lookupId.current;
    setSearching(true);
    setPersonalForm(null);
    setPickerError(null);
    setProductOptions(null);
    try {
      const resolved = accessToken ? await resolveIngredientName(accessToken, { name: parsed.name,
        current_food_id: target.currentFoodId, state: target.state }) : null;
      if (id !== lookupId.current) return;
      const match = resolved?.nutrition_match;
      const legacyOptions: NutritionProductOption[] = [];
      if (match?.group_id && !match.requires_split) {
        for (const profile of [match.profile, ...match.candidates]) {
          if (!profile || profile.group_id !== match.group_id) continue;
          legacyOptions.push({
            ...profile, name: parsed.name, state: resolved?.default_state || "unknown",
            source_state: profile.state, status: profile === match.profile && match.status === "estimated" ? "estimated" : "exact",
            estimate_basis: null, reason: null, calories_per_100g: null,
          });
        }
      }
      if (resolved?.options || legacyOptions.length) {
        setPicker((current) => current && { ...current, query: parsed.name, grams: target.key === null ? parsed.grams : current.grams });
        setProductOptions(resolved?.options || legacyOptions);
        return;
      }
      if (target.currentFoodId) {
        setProductOptions([]);
        return;
      }
      await applyProduct(resolved?.canonical_name || parsed.name, {
        grams: parsed.grams, state: resolved?.default_state || "unknown",
        name_translated: resolved?.display_name || parsed.name, name_language: resolved?.language || userLanguage,
        rematch: true,
      });
    } catch {
      if (id === lookupId.current) setPickerError("Не удалось выполнить поиск продукта.");
    } finally {
      if (id === lookupId.current) setSearching(false);
    }
  };

  const selectProduct = (option: NutritionProductOption) => {
    if (!picker) return;
    void applyProduct(option.name, {
      grams: picker.grams, state: option.state, selected_food_id: option.food_id,
      nutrition_context: "manual", name_translated: option.name_ru, name_language: "ru", rematch: true,
    });
  };

  const personalError = (err: unknown) => {
    const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    return typeof detail === "string" ? detail : "Не удалось выполнить действие. Проверь значения и попробуй снова.";
  };

  const requestPersonalEstimate = async () => {
    if (!picker || !accessToken || personalInFlight.current) return;
    const id = lookupId.current;
    personalInFlight.current = true;
    setPersonalBusy(true);
    setPickerError(null);
    try {
      const result = await estimatePersonalFood(accessToken, picker.query.trim());
      if (id === lookupId.current) setPersonalForm({
        values: Object.fromEntries(MACRO_FIELDS.map(([key]) => [key, String(result.macros[key])])) as PersonalForm["values"],
        estimateToken: result.estimate_token,
      });
    } catch (err) {
      if (id === lookupId.current) setPickerError(personalError(err));
    } finally { personalInFlight.current = false; setPersonalBusy(false); }
  };

  const submitPersonalFood = async () => {
    if (!picker || !personalForm || !accessToken || personalInFlight.current) return;
    const id = lookupId.current;
    const values = personalForm.values;
    if (MACRO_FIELDS.some(([key]) => !values[key].trim() || !Number.isFinite(Number(values[key].replace(",", "."))) || Number(values[key].replace(",", ".")) < 0)) {
      setPickerError("Заполни все четыре значения КБЖУ на 100 г.");
      return;
    }
    const macros = Object.fromEntries(MACRO_FIELDS.map(([key]) => [key, Number(values[key].replace(",", "."))])) as PersonalFoodMacros;
    personalInFlight.current = true;
    setPersonalBusy(true);
    setPickerError(null);
    try {
      const option = await createPersonalFood(accessToken, picker.query.trim(), macros, personalForm.estimateToken);
      if (id === lookupId.current) await applyProduct(option.name, {
        grams: picker.grams, state: option.state, selected_food_id: option.food_id,
        nutrition_context: "manual", name_translated: option.name_ru, name_language: userLanguage, rematch: true,
      });
    } catch (err) {
      if (id === lookupId.current) setPickerError(personalError(err));
    } finally { personalInFlight.current = false; setPersonalBusy(false); }
  };

  const productPicker = picker && (
    <form className="w-full space-y-2 rounded-xl border border-slate-200 bg-white p-3" onSubmit={(event) => {
      event.preventDefault();
      void findProducts();
    }}>
      <input aria-label="Название продукта" value={picker.query}
        onChange={(event) => openPicker(picker.key, event.target.value, picker.grams)}
        placeholder={picker.key === null ? "Например: рис 200" : "Например: рис"}
        className="w-full rounded-lg border border-slate-200 p-2 text-base" />
      <div className="flex flex-wrap gap-3 text-sm">
        <button type="submit" disabled={searching || recalculating || personalBusy} className="font-semibold text-green-800">
          {searching ? "Поиск…" : "Найти продукт"}
        </button>
        <button type="button" onClick={() => { lookupId.current += 1; setPicker(null); }}>Отмена</button>
      </div>
      {productOptions?.map((option) => (
        <button key={`${option.food_id}:${option.state}`} type="button" disabled={recalculating}
          onClick={() => selectProduct(option)}
          className="flex w-full flex-wrap justify-between gap-2 rounded-lg border border-slate-200 p-2 text-left text-sm">
          <span>
            {userLanguage === "en" ? option.name_en : option.name_ru}
            {option.source?.startsWith("personal_") && <span className="text-green-800"> · Мой продукт</span>}
            {option.status === "estimated" && <span className="text-amber-900" title={option.estimate_basis || option.reason || undefined}> · аналог</span>}
          </span>
          {option.calories_per_100g != null && (
            <span>{formatMealCalories(picker.grams > 0
              ? option.calories_per_100g * picker.grams / 100 : option.calories_per_100g)} ккал
              {picker.grams ? "" : " / 100 г"}</span>
          )}
        </button>
      ))}
      {productOptions?.length === 0 && (
        <div className="space-y-1 text-sm">
          <p>В каталоге нет подходящего продукта.</p>
          {accessToken && <div className="flex flex-wrap gap-3">
            <button type="button" disabled={personalBusy || recalculating} className="font-semibold text-green-800 underline"
              onClick={() => void requestPersonalEstimate()}>{personalBusy ? "Подождите…" : "Запрос КБЖУ"}</button>
            <button type="button" disabled={personalBusy || recalculating} className="font-semibold text-green-800 underline"
              onClick={() => { setPickerError(null); setPersonalForm(emptyPersonalForm()); }}>Ручной ввод</button>
          </div>}
          <button type="button" disabled={recalculating || personalBusy} className="text-green-800 underline"
            onClick={() => void applyProduct(picker.query.trim(), {
              grams: picker.grams, state: "unknown", nutrition_context: "manual", rematch: true,
            })}>Оставить без нутриентов</button>
        </div>
      )}
      {picker.currentFoodId?.startsWith("personal:") && !personalForm &&
        productOptions?.some(option => option.food_id === picker.currentFoodId && option.macros) &&
        <button type="button" disabled={personalBusy || recalculating} className="text-sm font-semibold text-green-800 underline"
          onClick={() => {
            const macros = productOptions.find(option => option.food_id === picker.currentFoodId)?.macros;
            if (macros) setPersonalForm({ values: Object.fromEntries(MACRO_FIELDS.map(([key]) => [key, String(macros[key])])) as PersonalForm["values"] });
          }}>Изменить КБЖУ</button>}
      {personalForm && <div className="space-y-2 rounded-lg border border-slate-200 p-3">
        <p className="text-sm font-semibold">КБЖУ на 100 г</p>
        {personalForm.estimateToken && <p className="text-xs text-amber-900">Значения предложены ИИ. Проверьте и при необходимости измените.</p>}
        <div className="grid grid-cols-2 gap-2">
          {MACRO_FIELDS.map(([key, label]) => <label key={key} className="text-xs text-slate-700">
            {label}
            <input aria-label={label} inputMode="decimal" value={personalForm.values[key]}
              onChange={(event) => setPersonalForm(current => current && ({ ...current, values: { ...current.values, [key]: event.target.value } }))}
              className="mt-1 w-full rounded-lg border border-slate-200 p-2 text-base" />
          </label>)}
        </div>
        <p className="text-xs text-slate-500">Продукт сохранится в вашем личном справочнике.</p>
        <button type="button" disabled={personalBusy || recalculating} className="font-semibold text-green-800 underline"
          onClick={() => void submitPersonalFood()}>Добавить мой продукт</button>
      </div>}
      {pickerError && <p role="alert" className="text-sm text-red-600">{pickerError}</p>}
    </form>
  );

  return (
    <div className="space-y-4">
      <MealGuidance meal={mealData} mealId={mealId} localTime={localTime} preview={preview} />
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

      <div className="space-y-1">
        <p className="text-sm font-semibold text-slate-900">Состав и вес (г):</p>
        <p className="text-xs leading-relaxed text-slate-600">расчёт приблизительный · возможны ошибки в весе и составе</p>
      </div>

      <div className="space-y-2">
        {Object.entries(mealData.ingredients).map(([name, entry]) => {
          const structured = typeof entry === "object" ? entry : null;
          const match = structured?.nutrition_match;
          const calories = structured?.nutrients?.calories?.value;
          const grams = structured?.grams ?? Number(ingredientGramsLabel(entry));
          const displayName = userLanguage === "en" ? match?.profile?.name_en || structured?.ingredient_name || name
            : match?.display_name_ru || (match?.group_id ? match.profile?.name_ru : null) || ingredientDisplayName(name, entry);
          const status = match?.status === "needs_clarification" ? "Уточните продукт"
            : match?.status === "unresolved" ? "Нет данных" : null;
          const estimate = match?.status === "estimated";
          return (
          <div
            key={structured?.meal_item_id != null ? `item:${structured.meal_item_id}` : name}
            className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          >
            <div className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-2 gap-y-1">
            <span className="min-w-0 break-words text-sm text-slate-800">{displayName}</span>
            <input
              type="number"
              min={0}
              step={1}
              placeholder="Вес, г"
              value={ingredientGramsLabel(entry)}
              aria-label={`Вес, ${displayName}`}
              onChange={(e) => {
                requestId.current += 1;
                setRecalculating(false);
                const weight = e.target.value === "" ? null : Number(e.target.value);
                if (picker?.key === name) setPicker({ ...picker, grams: weight ?? 0 });
                onMealDataChange({
                  ...mealData,
                  ingredients: setIngredientGrams(mealData.ingredients, name, weight),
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
              aria-label={`Удалить ${displayName}`}
            >
              <CircleMinus className="h-5 w-5" aria-hidden />
            </button>
            <button type="button" className="justify-self-start text-xs text-green-800 underline"
              aria-label={`Изменить, ${displayName}`}
              onClick={() => {
                setExpandedEstimate(null);
                if (picker?.key === name) { lookupId.current += 1; setPicker(null); }
                else openPicker(name, displayName, grams, match?.display_name_ru ? match.food_id || undefined : undefined, structured?.state, true);
              }} aria-expanded={picker?.key === name}>
              Изменить
            </button>
            <div className="col-span-2 flex flex-wrap items-center justify-end gap-x-2 gap-y-1 text-xs">
              {estimate && <button type="button" className="font-medium text-amber-900 underline"
                aria-label={`Уточнить, ${displayName}`} aria-expanded={expandedEstimate === name}
                title={match?.estimate_basis_ru || match?.reason}
                onClick={() => {
                  if (expandedEstimate === name) {
                    setExpandedEstimate(null);
                    if (picker?.key === name) { lookupId.current += 1; setPicker(null); }
                  } else {
                    setExpandedEstimate(name);
                    openPicker(name, displayName, grams, match?.food_id || undefined, structured?.state);
                  }
                }}>Уточнить</button>}
              {status && <span className="font-medium text-amber-900" title={match?.reason}>{status}</span>}
              {calories != null && <span className="whitespace-nowrap text-slate-600">{formatMealCalories(calories)} ккал</span>}
            </div>
            </div>
            {estimate && expandedEstimate === name && (
              <div className="rounded-lg bg-amber-50 p-2 text-xs text-amber-900">
                {match?.profile?.name_ru && <p className="font-medium">Профиль для расчёта: {match.profile.name_ru}.</p>}
                <p>{match?.reason || match?.estimate_basis_ru || "КБЖУ рассчитаны по подходящему профилю каталога."}</p>
              </div>
            )}
            {picker?.key === name && productPicker}
          </div>
          );
        })}
      </div>

      <div className="space-y-2">
        <button type="button" onClick={() => openPicker(null)} aria-expanded={picker?.key === null}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50">
          <Plus className="h-4 w-4" aria-hidden />
          Добавить ингредиент
        </button>
        {picker?.key === null && productPicker}
      </div>

      {recalcError && <p role="alert" className="text-sm text-red-600">{recalcError}</p>}
      {partial ? (
        <div role="status" className="space-y-1 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          <p className="font-semibold">{partial.calories === null ? "Калории не рассчитаны" : `Учтено: ${formatMealCalories(partial.calories)} ккал`}</p>
          <p>Итог блюда неполный. {partial.missing === 1 ? "Не учтён 1 ингредиент." : partial.missing > 1
            ? `Не учтено ингредиентов: ${partial.missing}.` : "Не все БЖУ рассчитаны."}</p>
        </div>
      ) : mealData.nutrition ? (
        <div className="rounded-xl bg-slate-50 p-3 text-sm text-slate-800">
          <p className="font-semibold">КБЖУ</p>
          <p>
            Калории: {formatMealCalories(mealData.nutrition.calories)} ккал | Б: {formatMealNutrient(mealData.nutrition.proteins)} г | Ж:{" "}
            {formatMealNutrient(mealData.nutrition.fats)} г | У: {formatMealNutrient(mealData.nutrition.carbohydrates)} г
          </p>
        </div>
      ) : null}

      {confirmingIncomplete ? (
        <div role="alert" className="space-y-2 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          <p>Часть данных не рассчитана. Можно вернуться к составу или сохранить неполный результат.</p>
          <button type="button" className="font-semibold underline" onClick={() => setConfirmIncompleteFor(null)}>
            Продолжить редактирование
          </button>
        </div>
      ) : <p className="text-sm font-medium text-slate-700">{savePrompt}</p>}

      <div className="flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={() => {
            if (incomplete && !confirmingIncomplete) setConfirmIncompleteFor(mealData.ingredients);
            else onPrimary();
          }}
          disabled={primaryDisabled || recalculating || personalBusy}
          className="flex-1 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:opacity-50"
        >
          {confirmingIncomplete && !primaryDisabled ? "Сохранить неполный результат" : primaryLabel}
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
