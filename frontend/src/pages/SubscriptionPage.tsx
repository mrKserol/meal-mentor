import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { authClient } from "../api/authApi";
import { LoadingState, ErrorState, EmptyState } from "../components/ui";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../hooks/useAuth";
import { optionDestination, optionStatus, subscriptionOptionUrl } from "../utils/addons";

interface Catalog {
  current_plan_code: string;
  ends_at: string | null;
  plans: Array<{
    code: string;
    name: string;
    price: number | null;
    currency: string;
    period_days: number;
    meal_limit: number | null;
    options: Record<string, "included" | "separate" | "unavailable">;
  }>;
  options: Array<{ code: string; price_kopecks: number | null; period_days: number | null; period_months: number | null }>;
}

const descriptions: Record<string, string> = {
  curator: "Для специалиста. Читайте дневники с согласия их владельцев. Консультации в опцию не входят.",
  additives: "Добавляйте свои добавки и отмечайте их приём в дневнике.",
  ai_chat: "Задавайте вопросы о своём питании в чате с ИИ.",
};

const planOrder = ["free", "standard", "premium"];
const primary = "mm-button mm-primary";
const secondary = "mm-button mm-soft";

function formatPrice(value: number | null | undefined, currency = "RUB") {
  if (value == null) return "Цена пока не указана";
  return /^[A-Z]{3}$/.test(currency)
    ? new Intl.NumberFormat("ru-RU", { style: "currency", currency, maximumFractionDigits: 2 }).format(value)
    : `${value} ${currency}`;
}

export function SubscriptionPage() {
  const { user, getAccessToken, logout } = useAuth();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [params, setParams] = useSearchParams();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const token = getAccessToken();

  useEffect(() => {
    const controller = new AbortController();
    setError(false);
    if (!token) return () => controller.abort();
    authClient.get<Catalog>("/users/me/subscription-catalog", {
      headers: { Authorization: `Bearer ${token}` },
      signal: controller.signal,
    }).then(response => setCatalog(response.data)).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, [retry, token]);

  const tab = params.get("tab") ?? ((catalog?.current_plan_code ?? user?.subscription_plan_code) === "standard" ? "options" : "plans");
  const plans = [...(catalog?.plans ?? [])].sort((a, b) => planOrder.indexOf(a.code) - planOrder.indexOf(b.code));
  const options = user?.options ?? [];
  const selectedOption = options.find(option => option.code === params.get("option"));
  const selectedPlan = plans.find(plan => plan.code === params.get("plan"));
  const visibleOptions = selectedOption ? [selectedOption] : options;
  const changeView = (next: Record<string, string>) => setParams(next, { replace: true, state });
  const back = () => {
    if (params.has("option") || params.has("plan")) {
      changeView({ tab });
    } else if (state?.canGoBack) {
      navigate(-1);
    } else {
      navigate("/onboarding/profile");
    }
  };

  return (
    <AppShell activeNav="profile" avatarFallback={user?.first_name?.trim()?.[0] ?? "?"} onLogout={async () => { await logout(); navigate("/login", { replace: true }); }} showMobileFab={false}>
      <div className="mm-page mx-auto w-full max-w-6xl space-y-4">
        <button type="button" className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-slate-700" onClick={back}>
          <ArrowLeft className="h-4 w-4" aria-hidden /> Назад
        </button>
        <header className="space-y-2">
          <h1 className="text-2xl font-bold text-slate-950">Тарифы и опции</h1>
          <p className="text-sm text-slate-600">Ваш тариф · {user?.subscription_status || catalog?.current_plan_code || "–"}
            {catalog?.ends_at ? ` · до ${new Date(catalog.ends_at).toLocaleDateString("ru-RU")}` : ""}
          </p>
        </header>
        <nav aria-label="Разделы подписки" className="grid max-w-md grid-cols-2 gap-2">
          {[["plans", "Тарифы"], ["options", "Опции"]].map(([value, name]) => (
            <button type="button" key={value} aria-pressed={tab === value} onClick={() => changeView({ tab: value })}
              className={tab === value ? primary : secondary}>{name}</button>
          ))}
        </nav>
        {error ? (
          <ErrorState title="Не удалось загрузить каталог" action={
            <button type="button" className={secondary} onClick={() => setRetry(value => value + 1)}>Повторить</button>
          } />
        ) : !catalog ? <LoadingState title="Загружаем условия…" /> : tab === "options" ? (
          <div className={selectedOption ? "grid max-w-lg gap-4" : "grid gap-4 md:grid-cols-3"}>
            {visibleOptions.length === 0 && <EmptyState title="Сейчас нет доступных опций" />}
            {visibleOptions.map(option => {
              const terms = catalog.options.find(item => item.code === option.code);
              const canChoose = option.eligible && !option.enabled && !option.included && !option.grant_id && option.source !== "manual";
              const compatiblePlans = plans.filter(plan => ["included", "separate"].includes(plan.options[option.code]));
              return (
                <section key={option.code} className="mm-panel flex flex-col gap-4">
                  <h2 className="text-mm-ink">{option.code === "curator" && !option.enabled ? "Стать куратором" : option.display_name}</h2>
                  <p className="text-sm text-slate-600">{descriptions[option.code]}</p>
                  <p className="font-semibold text-primary">{optionStatus(option)}</p>
                  {canChoose && (
                    <p className="text-sm text-slate-700">
                      {formatPrice(terms?.price_kopecks == null ? null : terms.price_kopecks / 100)}
                      {terms?.period_months ? ` · ${terms.period_months} мес.` : terms?.period_days ? ` · ${terms.period_days} дн.` : ""}
                    </p>
                  )}
                  <div className="mt-auto grid">
                    {option.enabled ? <Link className={primary} to={optionDestination(option.code)}>Открыть</Link>
                      : canChoose && !selectedOption ? <Link className={primary} to={subscriptionOptionUrl(option.code)} replace state={state}>Подключить</Link>
                      : canChoose ? <p role="status" className="rounded-xl bg-mm-soft p-3 text-center text-sm font-medium text-primary">Оформление пока недоступно.</p>
                      : !option.eligible && option.source !== "manual" && compatiblePlans.length > 0 ? (
                        <button type="button" className={secondary} onClick={() => changeView({ tab: "plans", feature: option.code })}>Сравнить тарифы</button>
                      ) : null}
                  </div>
                </section>
              );
            })}
          </div>
        ) : (
          <div className={selectedPlan ? "grid max-w-lg gap-4" : "grid gap-4 md:grid-cols-3"}>
            {plans.length === 0 && <EmptyState title="Сейчас нет тарифов для сравнения" />}
            {(selectedPlan ? [selectedPlan] : plans).map(plan => (
              <section key={plan.code} className={"mm-panel flex flex-col gap-4 " +
                (plan.code === catalog.current_plan_code ? "ring-2 ring-mm-accent" : "")}>
                <div>
                  <h2>{plan.name}</h2>
                  <p className="mt-1 text-sm text-mm-muted">
                    {plan.code === "free" && !plan.price ? "Бесплатно" : formatPrice(plan.price, plan.currency)}
                    {plan.period_days > 0 && " · " + plan.period_days + " дн."}
                  </p>
                </div>
                <div className="text-sm font-semibold empty:hidden">
                  {plan.meal_limit != null && (plan.meal_limit === -1
                    ? "Распознавания без дневного лимита"
                    : "Успешные распознавания за местные сутки · " + plan.meal_limit + " (фото и текст вместе)")}
                </div>
                <ul className="mt-auto divide-y divide-mm-line text-sm">
                  {options.map(option => (
                    <li key={option.code} className={"day-fact " +
                      (params.get("feature") === option.code ? "rounded-lg bg-mm-soft px-2" : "")}>
                      {option.display_name}
                      <b>{{ included: "Включено", separate: "Отдельно", unavailable: "Недоступно" }[plan.options[option.code] ?? "unavailable"]}</b>
                    </li>
                  ))}
                  <li className="day-fact">Аллергены <b>Бесплатно</b></li>
                </ul>
                <div className="grid empty:hidden md:min-h-11 md:empty:grid">
                  {plan.code === catalog.current_plan_code ? <p className="mm-button mm-soft">Ваш тариф</p>
                    : plan.code === "free" ? null
                    : selectedPlan ? <p role="status" className="rounded-xl bg-mm-soft p-3 text-center text-sm font-medium text-primary">Оформление пока недоступно.</p>
                    : <button type="button" className={primary} onClick={() => changeView({ tab: "plans", plan: plan.code })}>Выбрать {plan.name}</button>}
                </div>
              </section>
            ))}
          </div>
        )}
        <p className="text-sm text-mm-muted">Проверка аллергенов добровольна и бесплатна на всех тарифах.</p>
      </div>
    </AppShell>
  );
}
