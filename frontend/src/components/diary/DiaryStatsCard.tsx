import { useRef, useState } from "react";
import type { DiarySnapshot } from "../../types/diary";
import { Dialog } from "../ui/Dialog";
import { ANALYSIS_GROUPS, chartDayLabel, quantity, nutrientProfileFracDigits, nutrientProfilePeriodTitle } from "./diaryStatsUtils";

const metrics = [
  ["avg_calories", "Среднее за день", "Калории", "calories", "ккал", 0],
  ["avg_protein_g", "Белки", "Белки", "protein_g", "г", 1],
  ["avg_fat_g", "Жиры", "Жиры", "fat_g", "г", 1],
  ["avg_carbs_g", "Углеводы", "Углеводы", "carbs_g", "г", 1],
  ["avg_fiber_g", "Клетчатка", "Клетчатка", "fiber_g", "г", 1],
  ["avg_sugar_g", "Сахара всего", "Сахара всего", "sugar_g", "г", 1],
  ["avg_salt_g", "Соль", "Соль", "salt_g", "г", 2],
  ["avg_saturated_fat_g", "Насыщенные жиры", "Насыщенные жиры", "saturated_fat_g", "г", 1],
] as const;

export interface DiaryStatsCardProps { snapshot: DiarySnapshot | null }

export function DiaryStatsCard({ snapshot }: DiaryStatsCardProps) {
  const [period, setPeriod] = useState<"week" | "month">("week");
  const [metric, setMetric] = useState<(typeof metrics)[number][0]>("avg_calories");
  const chartRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const stats = snapshot?.[period];
  const days = stats?.days ?? [];
  const groups = ANALYSIS_GROUPS.map(group => ({ ...group, items: group.items.filter(item =>
    (group.title + " " + item.label).toLowerCase().includes(search.trim().toLowerCase())) }));
  const withData = Boolean(stats?.days_with_data);
  const [, , chartTitle, nutrientKey, unit, digits] = metrics.find(m => m[0] === metric) ?? metrics[0];
  const values = days.map(day => nutrientKey === "calories"
    ? (day.calories > 0 || day.nutrients?.calories != null ? day.calories : null)
    : day.nutrients?.[nutrientKey] ?? null);
  const maxValue = Math.max(0, ...values.map(value => value ?? 0));
  const hasDailyValues = values.some(value => value !== null);
  const numberLabel = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: digits, useGrouping: false });
  function selectMetric(key: (typeof metrics)[number][0]) {
    setMetric(key);
    if (window.matchMedia("(max-width: 767px)").matches) {
      chartRef.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
    }
  }
  return <section className="space-y-4">
    <div className="journal-switch" role="group" aria-label="Период статистики">
      <button aria-pressed={period === "week"} onClick={() => setPeriod("week")}>Неделя</button>
      <button aria-pressed={period === "month"} onClick={() => setPeriod("month")}>Месяц</button>
    </div>
    {stats && <div className="journal-grid">
      <div className="mm-panel space-y-3" ref={chartRef}>
        <div className="flex items-baseline justify-between gap-2">
          <h2 aria-live="polite">{chartTitle}</h2><span className="text-sm text-mm-muted">{unit}/день</span>
        </div>
        {days.length > 0 && <p className="text-sm text-mm-muted">{days[0].date.split("-").reverse().join(".")} – {days[days.length - 1].date.split("-").reverse().join(".")}</p>}
        {days.length > 0 && <div className={`journal-bars ${period === "week" ? "journal-bars-week" : ""}`} role="group" aria-label={`${chartTitle} по дням, ${unit}`}>
          {days.map((day, i) => {
            const value = values[i];
            const label = value === null ? "Нет данных" : quantity(value, unit, digits);
            const height = nutrientKey === "calories" ? (day.bar_percent || 0) : maxValue > 0 && value !== null ? 100 * value / maxValue : 0;
            return <div key={day.date} role="img" aria-label={`${day.date.split("-").reverse().join(".")}: ${label}`} title={`${day.date.split("-").reverse().join(".")}: ${label}`}>
              {period === "week" && <strong className="journal-bar-value">{value === null ? "–" : numberLabel.format(value)}</strong>}
              <i style={{ height: Math.min(100, Math.max(0, height)) + "%" }} />
              <span>{period === "week" || i % 6 === 2 ? chartDayLabel(day) : ""}</span>
            </div>;
          })}
        </div>}
        {!hasDailyValues && <p className="text-sm text-mm-muted">Нет данных за выбранный период.</p>}
      </div>
      <div className="mm-panel">
        <h2>Средние значения</h2>
        <div className="journal-metric-list" role="group" aria-label="Показатель графика">
          {metrics.map(([key, label, , , metricUnit, metricDigits]) => <button key={key} type="button" className="journal-line journal-metric" aria-pressed={metric === key} onClick={() => selectMetric(key)}><span>{label}</span>
            <b>{quantity(withData ? stats[key] : null, metricUnit, metricDigits)}</b></button>)}
        </div>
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
