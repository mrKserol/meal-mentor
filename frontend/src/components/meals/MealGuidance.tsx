import { useContext, useEffect, useMemo, useState } from "react";
import { AuthContext } from "../../context/AuthContext";
import { recalculateMealNutrition } from "../../api/mealsApi";
import { parseMealAdvice, screening, type MealCompositionState } from "../../utils/mealFlow";
import { AllergenNotice } from "./AllergenNotice";

export type GuidancePreview = {
  ingredients: MealCompositionState["ingredients"];
  localTime?: string;
  raw: Record<string, unknown>;
};

type Props = {
  meal: MealCompositionState;
  mealId?: number;
  localTime?: string;
  preview?: GuidancePreview;
};

export function MealGuidance({ meal, mealId, localTime, preview }: Props) {
  const auth = useContext(AuthContext);
  const account = auth?.user?.id;
  const getToken = auth?.getAccessToken;
  const { ingredients, confidence, possible_allergen_sources: sources, meal_observation: observation } = meal;
  // A new identity invalidates pending responses, including an A → B → A date change.
  const request = useMemo(() => ({ account, ingredients, mealId, localTime, sources, observation, confidence }),
    [account, ingredients, mealId, localTime, sources, observation, confidence]);
  const [response, setResponse] = useState<{ request: typeof request; raw: Record<string, unknown> }>();
  const edited = preview && preview.ingredients === ingredients && preview.localTime === localTime ? preview.raw : undefined;

  useEffect(() => {
    if (edited || !account) return;
    let current = true;
    const timer = window.setTimeout(() => {
      const token = getToken?.();
      if (!token) return;
      const saved = request.mealId ? { id: request.mealId, accessToken: token } : undefined;
      // Only preview the composition. Never replace the draft or its catalog receipts here.
      void recalculateMealNutrition(request.ingredients, saved, token, request.sources, request.localTime, request.observation, request.confidence)
        .then(raw => { if (current) setResponse({ request, raw }); })
        .catch(() => { if (current) setResponse({ request, raw: {} }); });
    }, 180);
    return () => { current = false; window.clearTimeout(timer); };
  }, [account, edited, getToken, request]);

  const raw = edited ?? (response?.request === request ? response.raw : undefined);
  const review = (raw && screening(raw).allergen_review) ?? meal.allergen_review;
  const advice = parseMealAdvice(raw?.meal_advice, localTime);
  return (
    <>
      {auth?.user?.allergen_check_enabled && auth.user.allergens.length > 0 &&
        <AllergenNotice review={review} failed={Boolean(raw && !review)} />}
      {advice && (
        <aside aria-label="Совет к приёму пищи" aria-live="polite"
          className="min-w-0 rounded-xl bg-slate-50 px-4 py-3 text-sm leading-5 text-slate-700">
          <h3 className="mb-1 font-semibold text-slate-900">Совет к приёму пищи</h3>
          <p>{advice.text}</p>
        </aside>
      )}
    </>
  );
}
