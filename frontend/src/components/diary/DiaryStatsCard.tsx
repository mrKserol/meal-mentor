import { useState } from "react";
import type { DiarySnapshot } from "../../types/diary";
import { Dialog } from "../ui/Dialog";
import { ANALYSIS_GROUPS, chartDayLabel, quantity, nutrientProfileFracDigits, nutrientProfilePeriodTitle } from "./diaryStatsUtils";

const metrics = [
  ["avg_protein_g", "Белки"], ["avg_fat_g", "Жиры"], ["avg_carbs_g", "Углеводы"],
  ["avg_fiber_g", "Клетчатка"], ["avg_sugar_g", "Сахара всего"],
  ["avg_salt_g", "Соль"], ["avg_saturated_fat_g", "Насыщенные жиры"],
] as const;

export interface DiaryStatsCardProps { snapshot: DiarySnapshot | null }

export function DiaryStatsCard({ snapshot }: DiaryStatsCardProps) {
  const [period, setPeriod] = useState<"week" | "month">("week");
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const stats = snapshot?.[period];
  const days = stats?.days ?? [];
  const groups = ANALYSIS_GROUPS.map(group => ({ ...group, items: group.items.filter(item =>
    (group.title + " " + item.label).toLowerCase().includes(search.trim().toLowerCase())) }));
  const withData = Boolean(stats?.days_with_data);
  return <section className="space-y-4">
    <div className="journal-switch" role="group" aria-label="Период статистики">
      <button aria-pressed={period === "week"} onClick={() => setPeriod("week")}>Неделя</button>
      <button aria-pressed={period === "month"} onClick={() => setPeriod("month")}>Месяц</button>
    </div>
    {stats && <div className="journal-grid">
      <div className="mm-panel space-y-3">
        <h2>Среднее за день</h2>
        {days.length > 0 && <p className="text-sm text-mm-muted">{days[0].date.split("-").reverse().join(".")} – {days[days.length - 1].date.split("-").reverse().join(".")}</p>}
        {withData ? <strong className="text-3xl text-mm-accent">{quantity(stats.avg_calories, "ккал", 0)}</strong>
          : <p>Нет дней с положительной калорийностью.</p>}
        <p className="text-sm text-mm-muted">Для среднего учтены дни с калорийностью выше нуля · {stats.days_with_data} из {days.length}</p>
        {days.length > 0 && <>
          <div className="journal-bars" aria-hidden>
            {days.map((day, i) => <div key={day.date}>
              <i style={{ height: Math.min(100, Math.max(0, day.bar_percent || 0)) + "%" }} />
              <span>{days.length <= 7 || i % 6 === 2 ? chartDayLabel(day) : ""}</span>
            </div>)}
          </div>
          <details><summary className="journal-link">Калории по дням</summary>
            {days.map(day => <p key={day.date} className="journal-line">{day.date.split("-").reverse().join(".")}<b>{quantity(day.calories, "ккал", 0)}</b></p>)}
          </details>
        </>}
      </div>
      <div className="mm-panel">
        <h2>Средние значения</h2>
        {metrics.map(([key,label]) => <p key={key} className="journal-line">{label}
          <b>{quantity(withData ? stats[key] : null, "г", key === "avg_salt_g" ? 2 : 1)}</b></p>)}
        <button className="mm-button mm-soft mt-4 w-full" onClick={() => setOpen(true)}>Нутриентный профиль</button>
      </div>
    </div>}
    {open && <Dialog open={open} onClose={() => {setOpen(false); setSearch("");}} dismissOnBackdrop title="Нутриентный профиль">
      <p className="my-3 text-sm text-mm-muted">{nutrientProfilePeriodTitle(period)}. Прочерк означает отсутствие данных. В сводке за период ноль также возможен, если содержание нутриента в продуктах неизвестно.</p>
      <label className="mm-field">Найти нутриент<input type="search" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <div className="journal-nutri sticky top-0 bg-mm-paper font-semibold"><span>Нутриент</span><span>Питание</span><span>Добавки</span></div>
      {groups.every(group => !group.items.length) && <p role="status">Ничего не найдено</p>}
      {groups.map(group => group.items.length > 0 && <section key={group.title}>
        <h3 className="mt-4 font-bold text-mm-accent">{group.title}</h3>
        {group.items.map(({key,label,unit}) => {
          const digits = nutrientProfileFracDigits(key);
          return <div key={key} className="journal-nutri"><span>{label}</span>
            <span>{quantity(stats?.detailed_avg_meals?.[key], unit, digits)}</span>
            <span>{quantity(stats?.detailed_avg_additives?.[key], unit, digits)}</span>
          </div>;
        })}
      </section>)}
    </Dialog>}
  </section>;
}
