import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "../ui";
import { addDaysYmd, diaryDateRange, ymdToRuLong } from "./diaryDates";

const weekdayFormat = new Intl.DateTimeFormat("ru-RU", {weekday: "short"});

type Props = {
  today: string;
  selected: string;
  markedDays: ReadonlySet<string>;
  onSelect: (date: string) => void;
};

export function DiaryDateStrip({ today, selected, markedDays, onSelect }: Props) {
  const tomorrow = addDaysYmd(today, 1);
  const firstRecorded = [...markedDays].filter(date => date <= tomorrow).sort()[0];
  const dates = useMemo(() => diaryDateRange(today, selected, firstRecorded), [today, selected, firstRecorded]);
  const strip = useRef<HTMLDivElement>(null);
  const focusSelected = useRef(false);
  const [edges, setEdges] = useState({start: false, end: false});

  const syncEdges = useCallback(() => {
    const node = strip.current;
    if (!node || !node.clientWidth) return;
    const start = node.scrollLeft <= 2;
    const end = node.scrollLeft + node.clientWidth >= node.scrollWidth - 2;
    setEdges(old => old.start === start && old.end === end ? old : {start, end});
  }, []);

  const reveal = useCallback((date: string) => {
    const node = strip.current;
    const button = node?.querySelector<HTMLButtonElement>(`[data-day="${date}"]`);
    if (!node || !button || !node.clientWidth) return;
    const area = node.getBoundingClientRect(), item = button.getBoundingClientRect();
    if (item.right > area.right) node.scrollLeft += item.right - area.right;
    if (item.left < area.left) node.scrollLeft += item.left - area.left;
    if (focusSelected.current) { button.focus({preventScroll: true}); focusSelected.current = false; }
    syncEdges();
  }, [syncEdges]);

  useEffect(() => {
    reveal(selected);
    const node = strip.current;
    if (!node) return;
    const observer = new ResizeObserver(() => reveal(selected));
    observer.observe(node);
    return () => observer.disconnect();
  }, [selected, dates, reveal]);

  function scrollWeek(direction: -1 | 1) {
    const node = strip.current;
    if (!node) return;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    node.scrollBy({left: direction * node.clientWidth, behavior: reduceMotion ? "auto" : "smooth"});
  }

  return <div className="mm-panel !p-3 diary-date-panel">
    <div className="flex items-center justify-between gap-1">
      <IconButton label="Предыдущие семь дней" disabled={edges.start} onClick={() => scrollWeek(-1)}><ChevronLeft size={20} aria-hidden /></IconButton>
      <input aria-label="Дата дневника" className="min-h-11 w-full min-w-0 rounded-xl bg-mm-bg px-1 text-center" type="date"
        value={selected} max={tomorrow} onChange={event => {
          if (event.target.value) onSelect(event.target.value > tomorrow ? tomorrow : event.target.value);
        }} />
      <IconButton label="Следующие семь дней" disabled={edges.end} onClick={() => scrollWeek(1)}><ChevronRight size={20} aria-hidden /></IconButton>
    </div>
    <div ref={strip} className="diary-date-strip" role="group" aria-label="Лента дат дневника" onScroll={syncEdges}>
      {dates.map(date => {
        const local = new Date(date + "T12:00:00");
        const active = date === selected;
        const marked = markedDays.has(date);
        return <button type="button" className="diary-date-cell" key={date} data-day={date} aria-pressed={active}
          aria-current={date === today ? "date" : undefined} aria-label={ymdToRuLong(date) + (marked ? ", есть данные" : "")}
          tabIndex={active ? 0 : -1} onClick={() => onSelect(date)} onKeyDown={event => {
            if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
            event.preventDefault();
            const next = addDaysYmd(date, event.key === "ArrowLeft" ? -1 : 1);
            if (next >= dates[0] && next <= dates[dates.length - 1]) { focusSelected.current = true; onSelect(next); }
          }}>
          <span className="diary-date-weekday">{weekdayFormat.format(local)}</span>
          <b>{local.getDate()}</b>
          <span className="diary-date-dot" data-marked={marked} aria-hidden />
        </button>;
      })}
    </div>
    <div className="mt-1 flex flex-wrap items-center justify-between gap-x-2 text-sm text-mm-muted">
      <span>{ymdToRuLong(selected)}</span>
      <button type="button" className="journal-link" onClick={() => {
        if (selected === today) reveal(today);
        else onSelect(today);
      }}>Сегодня</button>
    </div>
  </div>;
}
