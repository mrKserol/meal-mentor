import type { WebMealDayRow } from "../../types/mealsDay";
import { Link } from "react-router-dom";
import type { NutritionTarget } from "../../types/auth";
import type { DiarySnapshot } from "../../types/diary";
import { formatMealCalories as kcal, formatMealNutrient as grams } from "../../utils/mealFlow";
import { calorieBalance, shownTotal, waterAmounts, type Completeness } from "./summary";

type Props = {
  snapshot: DiarySnapshot;
  target: NutritionTarget | null;
  status: Completeness;
  rows: Map<number, WebMealDayRow>;
};

export function NutritionDiaryCard({ snapshot, target, status, rows }: Props) {
  const goal = target?.target_calories;
  const calories = shownTotal(snapshot, rows, "calories");
  const balance = calorieBalance(calories, goal, status);
  const ringValue = kcal(balance ? Math.abs(balance.left) : calories);
  const macros = [
    ["Белки", shownTotal(snapshot, rows, "protein_g"), target?.target_protein_g],
    ["Жиры", shownTotal(snapshot, rows, "fat_g"), target?.target_fat_g],
    ["Углеводы", shownTotal(snapshot, rows, "carbs_g"), target?.target_carbs_g],
  ] as const;
  return (
    <section className="day-summary" aria-label="Дневная сводка">
      <div className="day-energy">
        <div className="day-ring">
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle cx="60" cy="60" r="55" fill="none" stroke="#ffffff30" strokeWidth="8" />
            {balance && balance.percent > 0 && <circle cx="60" cy="60" r="55" fill="none"
              stroke={balance.left < 0 ? "#ffcf87" : "var(--mm-lime)"} strokeWidth="8"
              strokeLinecap="round" pathLength="100" strokeDasharray={balance.percent + " 100"} />}
          </svg>
          <div>
            <small>{balance ? balance.left < 0 ? "Сверх цели" : "Осталось" : "Учтено"}</small>
            <strong className={ringValue.length > 5 ? "compact" : undefined}>{ringValue}</strong>
            <small>ккал</small>
          </div>
        </div>
        <div className="min-w-0">
          {balance && <><small>Съедено</small><h2>{kcal(calories)} <span className="text-base">ккал</span></h2></>}
          {goal && goal > 0 ? <p>Цель {kcal(goal)} ккал</p> :
            <><p>Дневная цель не рассчитана</p>
              <Link className="inline-flex min-h-11 items-center text-mm-lime underline" to="/onboarding/profile">Заполнить профиль</Link></>}
          <p>Клетчатка {grams(shownTotal(snapshot, rows, "fiber_g"))}{target?.target_fiber_g != null && " / " + grams(target.target_fiber_g)} г</p>
          <p>Вода {waterAmounts(snapshot).total} мл</p>
        </div>
      </div>
      {status !== "complete" && <p className="mt-4 text-sm font-medium" role="status">
        {status === "partial" ? "Итог неполный. У части ингредиентов нет данных." : "Полноту расчёта проверить не удалось."}
        {" "}<Link to="/diary" className="underline">Открыть дневник</Link>
      </p>}
      <div className="day-macros">
        {macros.map(([label, amount, aim]) => {
          const value = amount;
          const pct = value != null && aim && aim > 0 ? value / aim * 100 : null;
          return <div key={label}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-1">{label}
              {pct != null && <small>{Math.round(pct)}%</small>}</div>
            <div className="day-track" aria-hidden><i style={{ width: Math.min(100, pct ?? 0) + "%" }} /></div>
            <span className="macro-value"><b>{grams(value)}</b><small>{aim != null && " / " + grams(aim)} г</small></span>
          </div>;
        })}
      </div>
    </section>
  );
}
