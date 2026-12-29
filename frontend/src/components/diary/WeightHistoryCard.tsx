import { Plus, Scale } from "lucide-react";

import type { WeightMeasurementPeriod, WeightMeasurementPoint } from "../../types/diary";
import { formatFixedRu } from "./diaryStatsUtils";

const WEIGHT_PERIOD_OPTIONS: { value: WeightMeasurementPeriod; label: string }[] = [
  { value: "1m", label: "1 мес" },
  { value: "3m", label: "3 мес" },
  { value: "6m", label: "6 мес" },
  { value: "1y", label: "1 год" },
  { value: "all", label: "Всё время" },
];

function formatWeightDateLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "2-digit" }).format(d);
}

function WeightTrendChart({ items }: { items: WeightMeasurementPoint[] }) {
  if (items.length === 0) {
    return (
      <div className="py-6 text-center text-mm-muted">
        Пока нет взвешиваний
      </div>
    );
  }

  const chartWidth = 320;
  const chartHeight = 150;
  const padX = 28;
  const padTop = 18;
  const padBottom = 34;
  const weights = items.map((it) => it.weight_kg);
  const minW = Math.min(...weights);
  const maxW = Math.max(...weights);
  const range = Math.max(maxW - minW, 1);
  const plotH = chartHeight - padTop - padBottom;
  const plotW = chartWidth - padX * 2;
  const points = items.map((it, index) => {
    const x = items.length === 1 ? chartWidth / 2 : padX + (plotW * index) / (items.length - 1);
    const y = padTop + ((maxW - it.weight_kg) / range) * plotH;
    return { x, y, item: it };
  });
  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");

  return (
    <div>
      {items.length > 5 && <p className="text-sm text-mm-muted">
        Минимум {formatFixedRu(minW)} кг · Максимум {formatFixedRu(maxW)} кг
      </p>}
      <svg
        width="100%"
        height={chartHeight}
        className="block h-auto w-full"
        viewBox={`0 0 ${chartWidth} ${chartHeight}`}
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label="График изменения веса"
      >
        <line x1={padX} x2={chartWidth - padX} y1={padTop + plotH} y2={padTop + plotH} stroke="var(--mm-line)" />
        <line x1={padX} x2={chartWidth - padX} y1={padTop} y2={padTop} stroke="var(--mm-line)" />
        {items.length > 1 ? (
          <polyline points={polyline} fill="none" stroke="var(--mm-accent)" strokeLinecap="round" strokeWidth="3" />
        ) : null}
        {points.map(({ x, y, item }, index) => (
          <g key={item.id}>
            <circle cx={x} cy={y} fill="var(--mm-accent)" r={items.length > 30 ? 1 : 3} />
            {items.length <= 5 && <text x={x} y={Math.max(12, y - 9)} fill="var(--mm-ink)" fontSize="11" fontWeight="700" textAnchor="middle">
              {formatFixedRu(item.weight_kg, 1)}
            </text>}
            {index === 0 || index === points.length - 1 || items.length <= 5 ? (
              <text x={x} y={chartHeight - 10} fill="var(--mm-muted)" fontSize="10" textAnchor="middle">
                {formatWeightDateLabel(item.measured_at)}
              </text>
            ) : null}
          </g>
        ))}
      </svg>
    </div>
  );
}

export interface WeightHistoryCardProps {
  targetKg?: number | null;
  onRetry?: () => void;
  weightKg: number | null;
  items: WeightMeasurementPoint[];
  phase: "idle" | "loading" | "ready" | "error";
  error: string | null;
  period: WeightMeasurementPeriod;
  onPeriodChange: (period: WeightMeasurementPeriod) => void;
  readonly?: boolean;
  onAddWeight?: () => void;
}

export function WeightHistoryCard({
  weightKg, targetKg, onRetry,
  items,
  phase,
  error,
  period,
  onPeriodChange,
  readonly = false,
  onAddWeight,
}: WeightHistoryCardProps) {
  return (
    <section className="journal-grid">
      <div className="mm-panel space-y-4">
        <div className="flex items-start justify-between gap-2">
          <div><h2>Текущий вес</h2>
            <strong className="text-3xl text-mm-accent">{weightKg == null ? "Не указан" : formatFixedRu(weightKg) + " кг"}</strong>
            {targetKg != null && <p className="text-mm-muted">Цель {formatFixedRu(targetKg)} кг</p>}
          </div>
          <Scale aria-hidden className="text-mm-accent" />
        </div>
        <div className="journal-switch" role="group" aria-label="Период взвешиваний">
          {WEIGHT_PERIOD_OPTIONS.map(item =>
            <button key={item.value} aria-pressed={period === item.value} onClick={() => onPeriodChange(item.value)}>{item.label}</button>)}
        </div>
        {phase === "error" ? <div role="alert">{error}{onRetry && <button className="mm-button mm-soft" onClick={onRetry}>Повторить</button>}</div>
          : phase !== "ready" ? <p role="status">Загружаем взвешивания…</p> : <WeightTrendChart items={items} />}
        {!readonly && onAddWeight && <button className="mm-button mm-primary w-full" onClick={onAddWeight}><Plus size={18} />Добавить взвешивание</button>}
      </div>
      {phase === "ready" && items.length > 0 && <div className="mm-panel">
        <h2>История веса</h2>
        <ul>{[...items].reverse().map(point => <li key={point.id} className="border-b border-mm-line py-3">
          <div className="flex flex-wrap justify-between gap-2">
            <time dateTime={point.measured_at}>{new Date(point.measured_at).toLocaleString("ru-RU", { dateStyle: "medium", timeStyle: "short" })}</time>
            <strong>{formatFixedRu(point.weight_kg)} кг</strong>
          </div>
          {point.waist_cm != null && <p>Талия {point.waist_cm} см</p>}
          {point.body_fat_percent != null && <p>Доля жира {point.body_fat_percent}%</p>}
          {point.notes && <p className="text-sm text-mm-muted">{point.notes}</p>}
        </li>)}</ul>
      </div>}
    </section>
  );
}
