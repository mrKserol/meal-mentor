import type { AdminSubscription } from "../api/adminApi";

export interface Option {
  code: string;
  display_name: string;
  included: boolean;
  enabled: boolean;
  eligible: boolean;
  source: "manual" | "free" | "included" | "option";
  grant_id: number | null;
  ends_at: string | null;
}

export function optionStatus(item: Option) {
  if (item.source === "manual") return item.enabled ? "Включено вручную" : "Отключено вручную";
  if (item.included) return "Включено";
  if (item.ends_at) return (item.enabled ? "Активно до " : "Приостановлено, срок до ") + new Date(item.ends_at).toLocaleString("ru-RU");
  return item.eligible ? "Доступно как опция" : "Недоступно на тарифе";
}

export async function confirmCancellation(sub: AdminSubscription, confirm: (text: string) => boolean, send: () => Promise<void>) {
  const who = sub.user_email || sub.user_name || "Пользователь";
  if (confirm(`Отменить подписку пользователя ${who} (ID ${sub.user_id}) на тариф «${sub.plan_name || sub.plan}»?\nПерейдёт на Free, данные останутся. Срок отдельных опций сохранится.`)) await send();
}

export function subscriptionOptionUrl(code: string) {
  return `/subscription?tab=options&option=${encodeURIComponent(code)}`;
}

export function optionDestination(code: string) {
  if (code === "ai_chat") return "/ai-chat";
  if (code === "curator") return "/curator";
  return "/onboarding/profile#additives";
}
