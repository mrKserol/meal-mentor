import type { DiarySnapshot } from "../../types/diary";
import type { WebMealDayRow } from "../../types/mealsDay";

export type Completeness = "complete" | "partial" | "unknown";

export function mealStatus(row?: WebMealDayRow): Completeness {
  if (!row) return "unknown";
  // Legacy rows have a null flag, as in the diary.
  return row.nutrition_complete === false ? "partial" : "complete";
}

export function dayStatus(snapshot: DiarySnapshot, rows: Map<number, WebMealDayRow>): Completeness {
  const states = snapshot.today_meals.map(meal => mealStatus(rows.get(meal.id)));
  if (states.includes("partial")) return "partial";
  return states.includes("unknown") ? "unknown" : "complete";
}

export function calorieBalance(value: number | null, goal: number | undefined, status: Completeness) {
  if (value == null || !goal || goal < 0 || status !== "complete") return null;
  return { left: goal - value, percent: Math.min(100, Math.max(0, value / goal * 100)) };
}

export function waterAmounts(snapshot: DiarySnapshot) {
  const food = Math.round(snapshot.today.water_g ?? 0);
  const drinks = Math.round(snapshot.today.additive_water_g ?? 0);
  return { food, drinks, total: food + drinks };
}

type Nutrient = "calories" | "protein_g" | "fat_g" | "carbs_g" | "fiber_g";

export function hasValue(row: WebMealDayRow | undefined, key: Nutrient) {
  if (!row) return false;
  return row.nutrition_complete !== false || row.items.some(item => item[key] != null);
}

export function shownTotal(snapshot: DiarySnapshot, rows: Map<number, WebMealDayRow>, key: Nutrient) {
  const total = snapshot.today[key];
  if (total !== 0 || !snapshot.today_meals.length) return total;
  if (snapshot.today_meals.some(meal => !rows.has(meal.id))) return null;
  return snapshot.today_meals.some(meal => hasValue(rows.get(meal.id), key)) ? total : null;
}
