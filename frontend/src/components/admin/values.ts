import type { AdminPlan, AdminPlanFeaturePayload, AdminUser } from "../../api/adminApi";

export const nameOf = (u: AdminUser) => u.first_name?.trim() || u.username || u.email || "ID " + u.id;
export const identity = (u: AdminUser) => nameOf(u) + " · ID " + u.id;
export const date = (value?: string | null) => {
  if (!value) return "–";
  const time = new Date(/(Z|[+-]\d\d:\d\d)$/i.test(value) ? value : value + "Z");
  return Number.isNaN(time.getTime())
    ? "–"
    : time.toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
};
export const statusLabel = (key: string) =>
  (
    ({
      active: "Активна",
      expired: "Истекла",
      cancelled: "Отменена",
      replaced: "Заменена",
      extended: "Продлена",
      revoked: "Отозвана",
      pending: "Ожидает",
    }) as Record<string, string>
  )[key] ?? key;

export const display = (v: unknown) =>
  v == null ? "Не задано" : v === false ? "Нет" : v === true ? "Да" : String(v);

export function featureValue(v: Omit<AdminPlanFeaturePayload, "feature_name">) {
  return display(
    v.value_type === "boolean" ? v.value_bool : v.value_type === "limit" ? v.value_int : v.value_text,
  );
}

export function included(plan: AdminPlan, code: string) {
  if (code === "curator") return false;
  const key = code + "_enabled";
  const feature = plan.features.find((f) => f.feature_key === key);
  if (!feature) return plan.code === "premium" && ["additives", "ai_chat"].includes(code);
  if (feature.value_type === "text") return !!feature.value_text;
  return !!(feature.value_type === "boolean" ? feature.value_bool : feature.value_int);
}

export function filterUsers(rows: AdminUser[], query: string, order: string) {
  const term = query.trim().toLocaleLowerCase("ru");
  const matches = rows.filter((u) =>
    [u.first_name, u.username, u.email, u.provider, u.id, u.telegram_id].some(
      (field) => field != null && String(field).toLocaleLowerCase("ru").includes(term),
    ),
  );
  if (order === "name") matches.sort((a, b) => nameOf(a).localeCompare(nameOf(b), "ru"));
  if (order === "id") matches.sort((a, b) => a.id - b.id);
  if (order === "plan")
    matches.sort((a, b) => a.subscription_status.localeCompare(b.subscription_status, "ru"));
  return matches;
}
