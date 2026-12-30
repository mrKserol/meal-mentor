import { Plus } from "lucide-react";

import type { WeightMeasurementPoint } from "../../types/diary";
import { formatFixedRu } from "./diaryStatsUtils";

function measurementDate(iso: string): Date {
  // The API historically serializes UTC timestamps without an offset.
  return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : iso + "Z");
}

function WeightTrendChart({ items }: { items: WeightMeasurementPoint[] }) {
  if (!items.length) {
    return <p className="py-4 text-mm-muted">Пока нет взвешиваний</p>;
  }
  const chartWidth = 320;
  const chartHeight = 120;
  const padX = 25;
  const padY = 14;
  const weights = items.map(it => it.weight_kg);
  const min = Math.min(...weights);
  const max = Math.max(...weights);
  const range = Math.max(max - min, 1);
  const midpoint = (min + max) / 2;
  const times = items.map(it => measurementDate(it.measured_at).getTime());
  const duration = times[times.length - 1] - times[0];
  const points = items.map((item, index) => {
    const fraction = items.length === 1 ? .5 : duration > 0 && Number.isFinite(times[index])
      ? (times[index] - times[0]) / duration : index / (items.length - 1);
    return {
      x: padX + (chartWidth - 2 * padX) * fraction,
      y: chartHeight / 2 - ((item.weight_kg - midpoint) / range) * (chartHeight - 2 * padY),
      item,
    };
  });
  return <svg className="journal-weight-chart block w-full" viewBox={`0 0 ${chartWidth} ${chartHeight}`}
    role="img" aria-label="График изменения веса">
    {points.length > 1 && <polyline points={points.map(p => `${p.x},${p.y}`).join(" ")} fill="none"
      stroke="var(--mm-accent)" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" />}
    {points.map(({ x, y, item }) => <circle key={item.id} cx={x} cy={y} r={items.length > 30 ? 1.5 : 3.8}
      fill="var(--mm-paper)" stroke="var(--mm-accent)" strokeWidth={items.length > 30 ? 1 : 2.5}>
      <title>{measurementDate(item.measured_at).toLocaleDateString("ru-RU")} · {formatFixedRu(item.weight_kg)} кг</title>
    </circle>)}
  </svg>;
}

export interface WeightHistoryCardProps {
  targetKg?: number | null;
  onRetry?: () => void;
  weightKg: number | null;
  items: WeightMeasurementPoint[];
  phase: "idle" | "loading" | "ready" | "error";
  error: string | null;
  readonly?: boolean;
  onAddWeight?: () => void;
  timezone?: string | null;
}

export function WeightHistoryCard({ weightKg, targetKg, onRetry, items, phase, error,
  readonly = false, onAddWeight, timezone }: WeightHistoryCardProps) {
  let dateOptions: Intl.DateTimeFormatOptions = timezone ? { timeZone: timezone } : {};
  try { new Intl.DateTimeFormat("ru-RU", dateOptions); } catch { dateOptions = { timeZone: "UTC" }; }
  const currentYear = new Intl.DateTimeFormat("ru-RU", { ...dateOptions, year: "numeric" }).format(new Date());
  const dateLabel = (iso: string) => {
    const date = measurementDate(iso);
    if (!Number.isFinite(date.getTime())) return "Дата не указана";
    const year = new Intl.DateTimeFormat("ru-RU", { ...dateOptions, year: "numeric" }).format(date);
    return new Intl.DateTimeFormat("ru-RU", { ...dateOptions, day: "numeric", month: "long", ...(year !== currentYear ? { year: "numeric" } : {}) }).format(date);
  };
  return <section className="mm-panel journal-weight-card space-y-3">
    <div className="flex items-center justify-between gap-2">
      <h2>Вес</h2>
      <strong className="journal-weight-current">{weightKg == null ? "Не указан" : formatFixedRu(weightKg) + " кг"}</strong>
    </div>
    {targetKg != null && <p className="text-sm text-mm-muted">Цель {formatFixedRu(targetKg)} кг</p>}
    {phase === "error" ? <div role="alert">{error}{onRetry && <button className="mm-button mm-soft" onClick={onRetry}>Повторить</button>}</div>
      : phase !== "ready" ? <p role="status">Загружаем взвешивания…</p> : <>
        <WeightTrendChart items={items} />
        {items.length > 0 && <ul className="journal-weight-list" aria-label="Взвешивания" tabIndex={items.length > 8 ? 0 : undefined}>
          {[...items].reverse().map(point => <li key={point.id} className="border-b border-mm-line py-3">
            <div className="flex flex-wrap justify-between gap-2">
              <time className="text-mm-muted" dateTime={point.measured_at} title={measurementDate(point.measured_at).toLocaleString("ru-RU", { ...dateOptions, dateStyle: "medium", timeStyle: "short" })}>{dateLabel(point.measured_at)}</time>
              <strong>{formatFixedRu(point.weight_kg)} кг</strong>
            </div>
            {point.waist_cm != null && <p>Талия {point.waist_cm} см</p>}
            {point.body_fat_percent != null && <p>Доля жира {point.body_fat_percent}%</p>}
            {point.notes && <p className="text-sm text-mm-muted">{point.notes === "weight at check-in" ? "Начальное взвешивание" : point.notes}</p>}
          </li>)}
        </ul>}
        {items.length >= 1000 && <p className="text-sm text-mm-muted">Последние {items.length} взвешиваний</p>}
      </>}
    {!readonly && onAddWeight && <button className="mm-button mm-soft w-full" onClick={onAddWeight}><Plus size={18} />Добавить взвешивание</button>}
  </section>;
}
