import { useContext, useEffect, useState } from "react";
import { recalculateMealNutrition } from "../../api/mealsApi";
import { AuthContext } from "../../context/AuthContext";
import { screening, type AllergenReview, type MealCompositionState } from "../../utils/mealFlow";

export function AllergenNotice({ meal, mealId }: { meal: MealCompositionState; mealId?: number }) {
  const auth = useContext(AuthContext);
  const user = auth?.user;
  const getAccessToken = auth?.getAccessToken;
  const active = Boolean(user?.allergen_check_enabled && user.allergens.length);
  const { ingredients, possible_allergen_sources: sources, allergen_review: initial } = meal;
  const [restored, setRestored] = useState<AllergenReview>();
  const [failed, setFailed] = useState(false);
  const account = user?.id;
  useEffect(() => {
    setRestored(undefined);
    setFailed(false);
    if (!active || initial) return;
    // Draft storage only contains general evidence. Ignore the preview's nutrient values.
    const token = getAccessToken?.();
    if (!token) { setFailed(true); return; }
    let current = true;
    const saved = mealId ? { id: mealId, accessToken: token } : undefined;
    void recalculateMealNutrition(ingredients, saved, token, sources).then(raw => {
      if (!current) return;
      const review = screening(raw).allergen_review;
      setRestored(review);
      setFailed(!review);
    }).catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [active, account, initial, ingredients, mealId, sources, getAccessToken]);
  if (!active) return null;
  const review = initial ?? restored;
  return (
    <aside role="status" aria-label="Возможные аллергены"
      className="space-y-1 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
      {!review && <p>{failed ? "Не удалось проверить состав. Уточните ингредиенты." : "Проверяем состав…"}</p>}
      {review?.warnings.map(w => (
        <p key={w.category} className="break-words">
          <strong>{w.label}</strong> · {w.level === "likely"
            ? "В распознанном составе есть вероятный источник"
            : "Возможно, блюдо содержит этот компонент"} – {w.source}. Уточните состав.
        </p>
      ))}
      {review?.uncertain && <p>Состав известен не полностью. Уточните ингредиенты у продавца.</p>}
      {review && !review.uncertain && !review.warnings.length &&
        <p>По доступному составу совпадений с выбранными категориями не найдено.</p>}
      {review?.limited && <p>Проверены только названия продуктов по словарю.</p>}
      <p className="text-xs leading-5">Фото и описание не исключают скрытые ингредиенты и перекрёстный контакт. Проверяйте этикетку.</p>
    </aside>
  );
}
