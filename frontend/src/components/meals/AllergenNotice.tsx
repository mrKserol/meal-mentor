import type { AllergenReview } from "../../utils/mealFlow";

export function AllergenNotice({ review, failed }: { review?: AllergenReview; failed: boolean }) {
  return (
    <aside role="status" aria-label="Возможные аллергены"
      className="space-y-1 rounded-xl border border-mm-line bg-mm-warning-bg px-4 py-3 text-sm text-mm-warning">
      {!review && <p>{failed ? "Не удалось проверить состав. Уточните ингредиенты." : "Проверяем состав…"}</p>}
      {review?.warnings.map(w => (
        <p key={w.category} className="break-words">
          <strong>{w.label}</strong> · {w.level === "likely"
            ? "В распознанном составе есть вероятный источник"
            : "Возможно, блюдо содержит этот компонент"} – {w.source}. Уточните состав.
        </p>
      ))}
      {review?.uncertain && <p>Состав известен не полностью. Уточните ингредиенты у продавца.</p>}
      {review && !review.uncertain && !review.warnings.length &&
        <p>По доступному составу совпадений с выбранными категориями не найдено.</p>}
      {review?.limited && <p>Проверены только названия продуктов по словарю.</p>}
      <p className="text-xs leading-5">Фото и описание не исключают скрытые ингредиенты и перекрёстный контакт. Проверяйте этикетку.</p>
    </aside>
  );
}
