import { PrivatePhoto } from "../PrivatePhoto";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Apple, ChevronLeft, ChevronRight, Coffee, Salad,
} from "lucide-react";

import { getMyNutritionTarget } from "../../api/authApi";
import type { MyNutritionTargetEnvelope } from "../../types/auth";
import { deleteMyMeal, getMyMealsForDay, shiftMyMealDate } from "../../api/diaryApi";
import { EditMealModal } from "../layout/EditMealModal";
import { Dialog, ConfirmDialog } from "../ui/Dialog";
import { quantity } from "./diaryStatsUtils";
import type { NutritionTarget } from "../../types/auth";
import { AdditiveIntakesDayModal } from "../additives/AdditiveIntakesDayModal";
import type { DayNutritionTotals, WebMealDayItemLine, WebMealDayRow, WebMealsDayResponse } from "../../types/mealsDay";
import { zeroDayNutritionTotals } from "../../types/mealsDay";
const DELETE_PANEL_PX = 96;

function formatLocalYmd(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function addDaysYmd(ymd: string, delta: number): string {
  const [y, mo, da] = ymd.split("-").map(Number);
  const dt = new Date(y, mo - 1, da + delta);
  return formatLocalYmd(dt);
}

function ymdToRuLong(ymd: string): string {
  const [y, mo, da] = ymd.split("-").map(Number);
  const dt = new Date(y, mo - 1, da);
  return new Intl.DateTimeFormat("ru-RU", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(
    dt,
  );
}

function getMealIcon(mt: string | null) {
  const m = (mt || "").toLowerCase();
  if (m === "breakfast") return Coffee;
  if (m === "lunch" || m === "dinner") return Salad;
  return Apple;
}

function pctCurrentTarget(current: number, target: number): number {
  if (target <= 0) return 0;
  return Math.round((100 * current) / target);
}

export function buildDayGoals(
  nutritionTarget: NutritionTarget | null,
  meals: WebMealDayRow[],
  additiveTotals: DayNutritionTotals,
) {
  const mealTotals = meals.reduce(
    (acc, meal) => ({
      calories: acc.calories + meal.calories,
      protein_g: acc.protein_g + (meal.protein_g ?? 0),
      fat_g: acc.fat_g + (meal.fat_g ?? 0),
      carbs_g: acc.carbs_g + (meal.carbs_g ?? 0),
      fiber_g: acc.fiber_g + (meal.fiber_g ?? 0),
      water_g: acc.water_g + (meal.water_g ?? 0),
    }),
    { calories: 0, protein_g: 0, fat_g: 0, carbs_g: 0, fiber_g: 0, water_g: 0 },
  );

  const totals = {
    calories: mealTotals.calories + additiveTotals.calories,
    protein_g: mealTotals.protein_g + additiveTotals.protein_g,
    fat_g: mealTotals.fat_g + additiveTotals.fat_g,
    carbs_g: mealTotals.carbs_g + additiveTotals.carbs_g,
    fiber_g: mealTotals.fiber_g + additiveTotals.fiber_g,
    water_g: mealTotals.water_g + additiveTotals.water_g,
  };

  const fields = [
    ["calories", "Калории", nutritionTarget?.target_calories, "ккал"],
    ["protein_g", "Белки", nutritionTarget?.target_protein_g, "г"],
    ["fat_g", "Жиры", nutritionTarget?.target_fat_g, "г"],
    ["carbs_g", "Углеводы", nutritionTarget?.target_carbs_g, "г"],
    ["fiber_g", "Клетчатка", nutritionTarget?.target_fiber_g, "г"],
    ["water_g", "Вода", null, "мл"],
  ] as const;
  return fields.map(([key,label,goal,unit]) => {
    const known = totals[key] !== 0 || meals.some(meal => mealValue(meal, key) != null);
    const value = known ? totals[key] : null;
    const target = goal != null && goal > 0 ? goal : null;
    return { key, label, value, target, unit,
      percent: value != null && target != null ? pctCurrentTarget(value, target) : null };
  });
}

type Metric = keyof DayNutritionTotals;

export function mealValue(meal: WebMealDayRow, key: Metric) {
  const value = meal[key];
  if (value !== 0 || meal.nutrition_complete !== false) return value ?? null;
  const known = meal.items.some(item => {
    if (key === "calories" || key === "protein_g" || key === "fat_g" || key === "carbs_g" || key === "fiber_g")
      return item[key] != null;
    const nutrient = key.replace(/_(mg|g)$/, "");
    return item.nutrients?.[nutrient]?.value != null;
  });
  return known ? value : null;
}

function macros(item: WebMealDayItemLine | WebMealDayRow) {
  const get = (key: "protein_g" | "fat_g" | "carbs_g") =>
    quantity("items" in item ? mealValue(item, key) : item[key], "г");
  return "Б " + get("protein_g") + " · Ж " + get("fat_g") + " · У " + get("carbs_g");
}

function predictionHeading(m: WebMealDayRow): string {
  const p = (m.display_prediction || m.prediction_translated || m.prediction || "").trim();
  if (p) return p;
  const u = (m.user_text || "").trim();
  if (u) return u.length <= 120 ? u : `${u.slice(0, 119)}…`;
  return "Приём пищи";
}

function SwipeMealRow({
  children,
  onDelete,
  onOpen,
  disabled,
}: {
  children: ReactNode;
  onDelete: () => void;
  onOpen: () => void;
  disabled?: boolean;
}) {
  const [offset, setOffset] = useState(0);
  const dragging = useRef(false);
  const startX = useRef(0);
  const startOffset = useRef(0);
  const pointerId = useRef<number | null>(null);
  const maxAbsDx = useRef(0);
  const suppressOpen = useRef(false);
  const offsetRef = useRef(0);
  offsetRef.current = offset;

  const clamp = useCallback((v: number) => Math.min(0, Math.max(-DELETE_PANEL_PX, v)), []);

  const onPointerDown = (e: React.PointerEvent) => {
    if (disabled) return;
    if (e.button !== 0) return;
    dragging.current = true;
    startX.current = e.clientX;
    startOffset.current = offset;
    maxAbsDx.current = 0;
    suppressOpen.current = false;
    pointerId.current = e.pointerId;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (!dragging.current || pointerId.current !== e.pointerId) return;
    const dx = e.clientX - startX.current;
    maxAbsDx.current = Math.max(maxAbsDx.current, Math.abs(dx));
    if (maxAbsDx.current > 12) suppressOpen.current = true;
    setOffset(clamp(startOffset.current + dx));
  };

  const endDrag = (e: React.PointerEvent) => {
    if (pointerId.current !== e.pointerId) return;
    dragging.current = false;
    pointerId.current = null;
    try {
      (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    setOffset((cur) => (cur < -DELETE_PANEL_PX / 2 ? -DELETE_PANEL_PX : 0));
  };

  const handleTap = () => {
    if (suppressOpen.current) return;
    if (offsetRef.current !== 0) {
      setOffset(0);
      return;
    }
    onOpen();
  };

  return (
    <div className="relative overflow-hidden rounded-2xl">
      <div
        className="absolute inset-y-0 right-0 z-0 w-[96px] mm-danger"
        hidden={offset === 0}
        aria-hidden={offset === 0}
      >
        <button
          type="button"
          disabled={disabled || offset === 0}
          onClick={(ev) => {
            ev.stopPropagation();
            void onDelete();
          }}
          className="h-full w-full text-center text-sm font-bold text-white transition hover:brightness-95 disabled:opacity-50"
        >
          Удалить
        </button>
      </div>
      <div
        role="button" tabIndex={0}
        onKeyDown={event => {
          if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onOpen(); }
          if (event.key === "Escape") setOffset(0);
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onClick={handleTap}
        style={{
          transform: `translateX(${offset}px)`,
          touchAction: "pan-y",
        }}
        className="relative z-10 cursor-pointer bg-mm-paper focus-visible:outline-offset-[-4px]"
      >
        {children}
      </div>
    </div>
  );
}

function sodiumMgToSaltG(sodiumMg: number): number {
  return Number((sodiumMg / 1000).toFixed(2));
}

function formatMealDateLine(dateLocal: string | undefined, timeLocal: string): string {
  if (!dateLocal) return `в ${timeLocal}`;
  const [y, m, d] = dateLocal.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  const weekday = new Intl.DateTimeFormat("ru-RU", { weekday: "long" }).format(dt);
  const dayMonth = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" }).format(dt);
  const weekdayCap = weekday.charAt(0).toUpperCase() + weekday.slice(1);
  return `${weekdayCap}, ${dayMonth} в ${timeLocal}`;
}

function MealDayDetailModal({
  meal,
  onClose,
  onEdit,
  onShiftDate,
  onDelete,
  readonly = false,
  shiftingDate = false,
  deleting = false,
}: {
  meal: WebMealDayRow;
  onClose: () => void;
  onEdit: () => void;
  onShiftDate?: (delta: 1 | -1) => void;
  onDelete?: () => void;
  readonly?: boolean;
  shiftingDate?: boolean;
  deleting?: boolean;
}) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [shift, setShift] = useState<1 | -1 | null>(null);
  const [zoom, setZoom] = useState(false);
  const photo = meal.meal_photo_large_url || meal.meal_photo_thumb_url;
  const sodium = mealValue(meal, "sodium_mg");
  return <Dialog open title={predictionHeading(meal)} onClose={onClose} dismissOnBackdrop busy={deleting || shiftingDate}>
    <div className="mt-3 space-y-3">
      <p className="text-sm text-mm-muted">{formatMealDateLine(meal.date_local, meal.time_local)}</p>
      {photo && <button className="block w-full" aria-label="Увеличить фото" onClick={() => setZoom(true)}>
        <PrivatePhoto src={photo} alt="Фото блюда" className="max-h-60 w-full rounded-xl object-cover" />
      </button>}
      <p>{meal.composition}</p>
      <MealNumbers meal={meal} />
      <button className="mm-button mm-soft w-full" aria-expanded={detailsOpen} onClick={() => setDetailsOpen(!detailsOpen)}>
        {detailsOpen ? "Свернуть" : "Подробнее"}
      </button>
      {detailsOpen && <>
        <p className="text-sm text-mm-muted">Клетчатка {quantity(mealValue(meal,"fiber_g"),"г")} · Сахар {quantity(mealValue(meal,"sugar_g"),"г")} · Соль {quantity(sodium == null ? null : sodiumMgToSaltG(sodium),"г",2)} · Насыщенные жиры {quantity(mealValue(meal,"saturated_fat_g"),"г")} · Вода {quantity(mealValue(meal,"water_g"),"г")}</p>
        <ul>{meal.items.map(item => <li key={item.id} className="border-b border-mm-line py-3">
          <b>{item.display_name || item.name_translated || item.item_name || "–"}</b> · {item.estimated_weight_g == null ? "Уточните вес" : quantity(item.estimated_weight_g,"г")}
          <p className="text-sm">{quantity(item.calories,"ккал",0)} · {macros(item)} · Клетчатка {quantity(item.fiber_g,"г")}</p>
          {item.nutrition_match?.status === "unresolved" && <p className="text-mm-warning">Нет данных</p>}
          {item.nutrition_match?.status === "needs_clarification" && <p className="text-mm-warning">Уточните продукт</p>}
          {item.nutrition_match?.status === "estimated" && <div className="text-sm text-mm-warning">
            {item.nutrition_match.estimate_basis_ru || item.nutrition_match.reason || "По каталогу"}
            {!readonly && <button className="mm-button mm-quiet" onClick={onEdit}>Уточнить</button>}
          </div>}
        </li>)}</ul>
      </>}
      {!readonly && <div className="flex flex-wrap gap-2">
        <button className="mm-button mm-primary grow" onClick={onEdit}>Редактировать</button>
        {onDelete && <button className="mm-button mm-danger grow" onClick={onDelete}>Удалить</button>}
        {onShiftDate && <div className="flex w-full flex-wrap gap-2">
          <button className="mm-button mm-soft grow" onClick={() => setShift(-1)}>На день назад</button>
          <button className="mm-button mm-soft grow" onClick={() => setShift(1)}>На день вперёд</button>
        </div>}
      </div>}
    </div>
    <ConfirmDialog open={shift != null} title="Перенести запись?" message={shift === -1 ? "На предыдущий день" : "На следующий день"}
      onClose={() => setShift(null)} confirmLabel="Перенести" busy={shiftingDate}
      onConfirm={() => { if (shift) onShiftDate?.(shift); setShift(null); }} />
    {photo && <Dialog open={zoom} title="Фото блюда" onClose={() => setZoom(false)} dismissOnBackdrop className="!w-[min(94vw,64rem)]">
      <PrivatePhoto src={photo} alt="Фото блюда" className="max-h-[75dvh] w-full object-contain" onClick={() => setZoom(false)} />
    </Dialog>}
  </Dialog>;
}

function MealNumbers({ meal }: { meal: WebMealDayRow }) {
  return <div>
    {meal.nutrition_complete === false && <p className="text-sm font-semibold text-mm-warning">Итог блюда неполный</p>}
    <strong className="text-mm-accent">{quantity(mealValue(meal,"calories"),"ккал",0)}</strong>
    <p className="text-sm text-mm-muted">{macros(meal)}</p>
  </div>;
}

function MealDayRowContent({ meal }: { meal: WebMealDayRow }) {
  const thumb = meal.meal_photo_thumb_url || meal.meal_photo_large_url;
  const Icon = getMealIcon(meal.meal_type);
  return <div className="flex items-start gap-3 p-4">
    <div className="relative grid size-14 shrink-0 place-items-center overflow-hidden rounded-xl bg-mm-soft text-mm-accent sm:size-20">
      <Icon aria-hidden />
      {thumb && <PrivatePhoto src={thumb} alt="" className="absolute inset-0 size-full object-cover" loading="lazy" />}
    </div>
    <div className="min-w-0 grow">
      <p className="text-sm text-mm-muted">{meal.meal_type_label} · {meal.time_local}</p>
      <h3 className="font-bold">{predictionHeading(meal)}</h3>
      <p className="my-1 hidden text-sm text-mm-muted md:block">{meal.composition}</p>
      <MealNumbers meal={meal} />
    </div>
    <ChevronRight className="hidden shrink-0 self-center text-mm-muted sm:block" size={18} />
  </div>;
}

interface MealHistoryDaySectionProps {
  today?: string;
  accessToken: string;
  nutritionTarget: NutritionTarget | null;
  onMealsChanged?: () => void;
  onAddMealForDay?: (dateYmd: string) => void;
  /** Увеличивается после сохранения приёма из модалки — перезагрузка списка за выбранный день. */
  refreshToken?: number;
  readonly?: boolean;
  initialOpenMealId?: number | null;
  getMealsForDay?: (accessToken: string, dateYmd: string) => Promise<WebMealsDayResponse>;
  getNutritionTargetForDay?: (accessToken: string, dateYmd: string) => Promise<MyNutritionTargetEnvelope>;
}

export function MealHistoryDaySection({
  today,
  accessToken,
  nutritionTarget,
  onMealsChanged,
  onAddMealForDay,
  refreshToken = 0,
  readonly = false,
  initialOpenMealId = null,
  getMealsForDay = getMyMealsForDay,
  getNutritionTargetForDay = getMyNutritionTarget,
}: MealHistoryDaySectionProps) {
  // The rolling week ends on the account’s local day, which may differ from the browser date.
  const [day, setDay] = useState(() => today ?? formatLocalYmd(new Date()));
  const [items, setItems] = useState<WebMealDayRow[]>([]);
  const [dayNutritionTarget, setDayNutritionTarget] = useState<NutritionTarget | null>(nutritionTarget);
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<WebMealDayRow | null>(null);
  const [editingMeal, setEditingMeal] = useState<WebMealDayRow | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [shiftingMealId, setShiftingMealId] = useState<number | null>(null);
  const [additiveTotals, setAdditiveTotals] = useState<DayNutritionTotals>(zeroDayNutritionTotals);
  const [additiveModalOpen, setAdditiveModalOpen] = useState(false);
  const openedInitialMealIdRef = useRef<number | null>(null);

  const [remove, setRemove] = useState<WebMealDayRow | null>(null);
  const [actionError, setActionError] = useState("");
  const latest = useRef(0);
  const load = useCallback(async () => {
    const request = ++latest.current;
    setPhase("loading");
    setError(null);
    try {
      const [mealsRes, targetRes] = await Promise.all([
        getMealsForDay(accessToken, day),
        getNutritionTargetForDay(accessToken, day),
      ]);
      if (request !== latest.current) return;
      setItems(mealsRes.items);
      setAdditiveTotals(mealsRes.additive_totals ?? zeroDayNutritionTotals());
      setDayNutritionTarget(targetRes.nutrition_target);
      setPhase("ready");
    } catch (e) {
      if (request !== latest.current) return;
      setError(e instanceof Error ? e.message : "Не удалось загрузить приёмы");
      setPhase("error");
    }
  }, [accessToken, day, getMealsForDay, getNutritionTargetForDay]);

  useEffect(() => {
    void load();
  }, [load, refreshToken]);

  useEffect(() => {
    if (initialOpenMealId == null) {
      openedInitialMealIdRef.current = null;
      return;
    }
    if (openedInitialMealIdRef.current === initialOpenMealId) return;
    if (phase !== "ready") return;

    const meal = items.find((item) => item.id === initialOpenMealId);
    if (!meal) return;

    setDetail(meal);
    openedInitialMealIdRef.current = initialOpenMealId;
  }, [initialOpenMealId, items, phase]);

  const todayYmd = useMemo(() => today ?? formatLocalYmd(new Date()), [today]);
  const tomorrowYmd = useMemo(() => addDaysYmd(todayYmd, 1), [todayYmd]);
  const dateLabel = useMemo(() => ymdToRuLong(day), [day]);
  const dayGoals = useMemo(
    () => buildDayGoals(dayNutritionTarget, items, additiveTotals),
    [dayNutritionTarget, items, additiveTotals],
  );

  useEffect(() => {
    if (day > tomorrowYmd) setDay(tomorrowYmd);
  }, [day, tomorrowYmd]);

  const handleDelete = async (id: number) => {
    if (deletingId != null) return;
    setDeletingId(id);
    try {
      await deleteMyMeal(accessToken, id);
      setRemove(null);
      setDetail((d) => (d?.id === id ? null : d));
      await load();
      onMealsChanged?.();
    } catch {
      setActionError("Не удалось удалить запись. Попробуйте ещё раз.");
    } finally {
      setDeletingId(null);
    }
  };

  const handleShiftDate = async (id: number, delta: 1 | -1) => {
    if (shiftingMealId != null) return;
    setShiftingMealId(id);
    try {
      await shiftMyMealDate(accessToken, id, delta);
      setDetail(null);
      await load();
      onMealsChanged?.();
    } catch {
      setActionError("Не удалось перенести запись.");
    } finally {
      setShiftingMealId(null);
    }
  };

  return (
    <section>
      <div className="journal-grid">
        <div className="space-y-4">
          <div className="mm-panel !p-3">
            <div className="flex items-center justify-between gap-1">
              <button className="mm-button mm-icon mm-soft" aria-label="Предыдущий день" onClick={() => setDay(addDaysYmd(day,-1))}><ChevronLeft /></button>
              <input aria-label="Дата дневника" className="min-h-11 w-full min-w-0 rounded-xl bg-mm-bg px-1 text-center" type="date" value={day} max={tomorrowYmd}
                onChange={event => { if (event.target.value) setDay(event.target.value > tomorrowYmd ? tomorrowYmd : event.target.value); }} />
              <button className="mm-button mm-icon mm-soft" aria-label="Следующий день" disabled={day >= tomorrowYmd} onClick={() => setDay(addDaysYmd(day,1))}><ChevronRight /></button>
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-between text-sm text-mm-muted">
              <span>{dateLabel}</span>
              {day !== todayYmd && <button className="journal-link" onClick={() => setDay(todayYmd)}>Сегодня</button>}
            </div>
          </div>
          {phase === "ready" && <div className="journal-goals space-y-2">
            <h2 className="sr-only md:not-sr-only">Сводка дня</h2>
            {!dayNutritionTarget && <p>На эту дату цели не рассчитаны.</p>}
            {items.some(m => m.nutrition_complete === false) && <p className="rounded-xl bg-mm-warning-bg p-3 text-sm text-mm-warning">Итог дня неполный. Учтены только известные значения.</p>}
            {dayGoals.map(({key,label,value,target,unit,percent}) => <div key={key}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
                {label}
                <span><strong className={key === "calories" ? "text-2xl" : "text-base"}>{quantity(value,unit,key === "calories" ? 0 : 1)}</strong>
                  {target != null && " / " + quantity(target,unit,key === "calories" ? 0 : 1)}
                  {percent != null && " · " + percent + "%"}</span>
              </div>
              {percent != null && <progress aria-label={label} max={100} value={Math.min(100,percent)} />}
            </div>)}
          </div>}
          {!readonly && <div className="flex flex-wrap gap-2">
            {onAddMealForDay && <button className="mm-button mm-primary grow" onClick={() => onAddMealForDay(day)}>+ Приём пищи</button>}
            <button className="mm-button mm-soft grow" onClick={() => setAdditiveModalOpen(true)}>Добавки и вода</button>
          </div>}
        </div>
        <div className="space-y-3">
          <h2>История приёмов пищи</h2>
          {phase === "loading" && <p role="status">Загружаем записи…</p>}
          {phase === "error" && <div role="alert" className="mm-panel">{error}<button className="journal-link" onClick={load}>Повторить</button></div>}
          {phase === "ready" && !items.length && <p className="mm-panel">За этот день записей нет.</p>}
          {phase === "ready" && items.map(meal => readonly ?
            <div key={meal.id} className="rounded-2xl bg-mm-paper" tabIndex={0} role="button" onClick={() => setDetail(meal)}
              onKeyDown={e => { if (e.key === "Enter" || e.key === " ") {e.preventDefault(); setDetail(meal);} }}>
              <MealDayRowContent meal={meal} />
            </div> :
            <SwipeMealRow key={meal.id} disabled={deletingId === meal.id} onDelete={() => setRemove(meal)} onOpen={() => setDetail(meal)}>
              <MealDayRowContent meal={meal} />
            </SwipeMealRow>)}
        </div>
      </div>
      {detail ? (
        <MealDayDetailModal
          meal={detail}
          readonly={readonly}
          onClose={() => setDetail(null)}
          onEdit={() => {
            setEditingMeal(detail);
            setDetail(null);
          }}
          onShiftDate={!readonly ? (delta) => void handleShiftDate(detail.id, delta) : undefined}
          onDelete={!readonly ? () => setRemove(detail) : undefined}
          shiftingDate={shiftingMealId === detail.id}
          deleting={deletingId === detail.id}
        />
      ) : null}

      {!readonly ? (
        <EditMealModal
          open={editingMeal != null}
          meal={editingMeal}
          accessToken={accessToken}
          onClose={() => setEditingMeal(null)}
          onSaved={() => {
            void load();
            onMealsChanged?.();
          }}
        />
      ) : null}

      <ConfirmDialog open={!!remove} destructive busy={deletingId != null} title="Удалить приём пищи?"
        message={remove && predictionHeading(remove)} confirmLabel="Удалить" onClose={() => setRemove(null)}
        onConfirm={() => { if (remove) void handleDelete(remove.id); }} />
      <Dialog open={!!actionError} title="Ошибка" onClose={() => setActionError("")}><p role="alert">{actionError}</p></Dialog>
      <AdditiveIntakesDayModal
        open={additiveModalOpen}
        dateYmd={day}
        accessToken={accessToken}
        onClose={() => setAdditiveModalOpen(false)}
        onChanged={() => {
          void load();
          onMealsChanged?.();
        }}
      />
    </section>
  );
}
