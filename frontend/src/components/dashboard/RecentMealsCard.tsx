import { Link } from "react-router-dom";
import { ChevronRight, Utensils } from "lucide-react";
import { PrivatePhoto } from "../PrivatePhoto";
import { Panel } from "../ui";
import type { WebMealDayRow } from "../../types/mealsDay";
import type { MealHistoryItem } from "../../utils/recentMeals";
import { formatMealCalories, formatMealNutrient } from "../../utils/mealFlow";
import { hasValue } from "./summary";

type Props = { items: MealHistoryItem[]; rows: Map<number, WebMealDayRow> };

export function RecentMealsCard({ items, rows }: Props) {
  return <Panel className="day-meals">
    <div className="flex flex-wrap items-center justify-between gap-x-2">
      <h2>Приёмы пищи</h2>
      <Link to="/diary" className="inline-flex min-h-11 items-center text-sm font-semibold text-primary">
        Все записи <ChevronRight size={16} aria-hidden />
      </Link>
    </div>
    {!items.length && <p className="py-6 text-center text-mm-muted">Сегодня пока нет записей.</p>}
    {items.map(meal => {
      const row = rows.get(Number(meal.id));
      const nutrient = (key: "protein_g" | "fat_g" | "carbs_g" | "fiber_g") =>
        formatMealNutrient((row ? hasValue(row, key) : meal[key] !== 0) ? meal[key] : null);
      return <Link key={meal.id} to={"/diary?mealId=" + encodeURIComponent(meal.id)}
        className="day-meal group">
        {meal.thumbUrl ?
          <PrivatePhoto src={meal.thumbUrl} alt="" className="day-thumb object-cover" loading="lazy" /> :
          <span className="day-thumb grid place-items-center bg-mm-soft text-mm-accent"><Utensils size={20} aria-hidden /></span>}
        <div className="min-w-0 grow">
          <h3 className="font-semibold leading-snug group-hover:underline">{meal.predictionLine}</h3>
          <p>{meal.time} · Клетчатка {nutrient("fiber_g")} г</p>
          <p>Б {nutrient("protein_g")} г · Ж {nutrient("fat_g")} г · У {nutrient("carbs_g")} г</p>
          {row?.nutrition_complete === false && <strong className="text-sm text-mm-warning">Итог блюда неполный</strong>}
        </div>
        <div className="max-w-[30%] shrink-0 text-right">
          <b>{formatMealCalories((row ? hasValue(row, "calories") : meal.calories !== 0) ? meal.calories : null)}</b>
          <p>ккал</p>
        </div>
        <ChevronRight size={16} className="hidden shrink-0 text-mm-muted sm:block" aria-hidden />
      </Link>;
    })}
  </Panel>;
}
