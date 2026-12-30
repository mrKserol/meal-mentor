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

/** Last seven days plus complete earlier weeks until the oldest recorded day. */
export function diaryDateRange(today: string, selected: string, firstRecorded?: string): string[] {
  const tomorrow = addDaysYmd(today, 1);
  const daysBack = firstRecorded ? Math.round((Date.parse(today) - Date.parse(firstRecorded)) / 86400000) : 0;
  const extraWeeks = Math.max(0, Math.ceil((daysBack - 6) / 7));
  const earliest = addDaysYmd(today, -6 - extraWeeks * 7);
  // Manual date selection still works before the existing history without filling an empty gap.
  if (selected < earliest) return Array.from({length: 7}, (_, i) => addDaysYmd(selected, i));
  return Array.from({length: 8 + extraWeeks * 7}, (_, i) => addDaysYmd(tomorrow, i - 7 - extraWeeks * 7));
}
