import {
  formatMealCalories, formatMealNutrient, ingredientGramsLabel,
  knownIngredientCalories, type MealCompositionState,
} from "../../utils/mealFlow";

export function needsReview(meal: MealCompositionState) {
  return meal.nutrition_complete === false ||
    Object.values(meal.ingredients).some(entry => !ingredientGramsLabel(entry));
}

export function MealTotals({ meal }: { meal: MealCompositionState }) {
  const { ingredients, nutrition } = meal;
  if (!Object.keys(ingredients).length) return null;
  if (needsReview(meal)) {
    // A weight can be cleared before the new server preview arrives.
    const known = Object.fromEntries(Object.entries(ingredients)
      .map(([key, entry]) => [key, ingredientGramsLabel(entry) ? entry : { grams: null }]));
    const partial = knownIngredientCalories(known);
    return <div role="status" className="rounded-xl bg-mm-warning-bg p-3 text-sm text-mm-warning">
      <strong>{partial.calories === null ? "Калории не рассчитаны" :
        "Учтено: " + formatMealCalories(partial.calories) + " ккал"}</strong>
      <p>Итог блюда неполный. {partial.missing === 1 ? "Не учтён 1 ингредиент." : partial.missing > 1
        ? "Не учтено ингредиентов: " + partial.missing + "." : "Не все БЖУ рассчитаны."}</p>
    </div>;
  }
  if (!nutrition) return <p role="status">КБЖУ не рассчитаны.</p>;
  return <section aria-label="КБЖУ блюда" className="meal-totals">
    <strong>{formatMealCalories(nutrition.calories)} ккал</strong>
    <dl>{([
      ["Белки", nutrition.proteins], ["Жиры", nutrition.fats], ["Углеводы", nutrition.carbohydrates],
    ] as const).map(([label, amount]) =>
      <div key={label}><dt>{label}</dt><dd>{formatMealNutrient(amount)} г</dd></div>)}
    </dl>
  </section>;
}
