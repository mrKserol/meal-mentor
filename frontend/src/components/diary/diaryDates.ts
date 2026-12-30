export function formatLocalYmd(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function addDaysYmd(ymd: string, delta: number): string {
  const [y, mo, da] = ymd.split("-").map(Number);
  const dt = new Date(y, mo - 1, da + delta, 12);
  return formatLocalYmd(dt);
}

export function ymdToRuLong(ymd: string): string {
  const [y, mo, da] = ymd.split("-").map(Number);
  const dt = new Date(y, mo - 1, da, 12);
  return new Intl.DateTimeFormat("ru-RU", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(
    dt,
  );
}

/** Calendar-only range, never a request for historical data. */
export function diaryDateRange(today: string, selected: string): string[] {
  const tomorrow = addDaysYmd(today, 1);
  const earliest = addDaysYmd(today, -90);
  const last = selected < earliest ? addDaysYmd(selected, 6) : tomorrow;
  return Array.from({ length: 92 }, (_, i) => addDaysYmd(last, i - 91));
}
