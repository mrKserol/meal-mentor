import { RouteStatus } from "../components/layout/PublicPage";
import { Panel, Button, Disclosure } from "../components/ui";
import axios from "axios";
import type { ChangeEvent } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import type { LucideIcon } from "lucide-react";
import {
  Bean,
  Cherry,
  ChevronDown,
  Citrus,
  Egg,
  Fish,
  Milk,
  Nut,
  Save,
  Shrimp,
  Target,
  Trees,
  UserRound,
  Wheat,
} from "lucide-react";

import { AdditivesProfileBlock } from "../components/additives/AdditivesProfileBlock";
import { AppShell } from "../components/layout/AppShell";
import { optionDestination, optionStatus, subscriptionOptionUrl } from "../utils/addons";
import { MyCurators } from "../components/MyCurators";
import { useAuth } from "../hooks/useAuth";
import type { ProfileUpdatePayload, User } from "../types/auth";
import { formatMealCalories } from "../utils/mealFlow";
import { deriveGoalFromWeights, getActivityLevelLabel, getGoalLabel, subscriptionIsFree } from "../utils/profileLabels";

type ProfileFormState = {
  sex: string;
  birth_date: string;
  height_cm: string;
  weight_kg: string;
  activity_level: string;
  target_weight_kg: string;
  allergen_check_enabled: boolean;
  allergens: string[];
};

const activityDetails: Record<string, string> = {
  "1.2": "Без спортивных нагрузок",
  "1.375": "Тренировки 1–3 раза в неделю",
  "1.55": "Интенсивные тренировки 3–5 раз в неделю",
  "1.725": "Ежедневные нагрузки",
  "1.9": "Физический труд или профессиональный спорт",
};

const ALLERGEN_OPTIONS: { key: string; label: string; Icon: LucideIcon }[] = [
  { key: "dairy", label: "Молочные продукты", Icon: Milk },
  { key: "milk_protein", label: "Молочный белок", Icon: Milk },
  { key: "lactose", label: "Лактоза", Icon: Milk },
  { key: "sesame", label: "Кунжут", Icon: Bean },
  { key: "crustaceans", label: "Ракообразные", Icon: Shrimp },
  { key: "wheat", label: "Пшеница", Icon: Wheat },
  { key: "eggs", label: "Яйца", Icon: Egg },
  { key: "peanuts", label: "Арахис", Icon: Nut },
  { key: "shellfish", label: "Моллюски", Icon: Shrimp },
  { key: "gluten", label: "Глютен", Icon: Wheat },
  { key: "fish", label: "Рыба", Icon: Fish },
  { key: "soy", label: "Соя", Icon: Bean },
  { key: "tree_nuts", label: "Древесные орехи", Icon: Trees },
  { key: "citrus", label: "Цитрусовые", Icon: Citrus },
  { key: "nightshades", label: "Помидоры / пасленовые", Icon: Cherry },
];

const KNOWN_ALLERGEN_KEYS = new Set(ALLERGEN_OPTIONS.map((o) => o.key));

const emptyForm: ProfileFormState = {
  sex: "",
  birth_date: "",
  height_cm: "",
  weight_kg: "",
  activity_level: "",
  target_weight_kg: "",
  allergen_check_enabled: false,
  allergens: [],
};

function userToForm(u: User): ProfileFormState {
  const sexRaw = u.sex ?? "";
  const sexNormalized = sexRaw === "male" || sexRaw === "female" ? sexRaw : "";
  return {
    sex: sexNormalized,
    birth_date: u.birth_date ?? "",
    height_cm: u.height_cm != null ? String(u.height_cm) : "",
    weight_kg: u.weight_kg != null ? String(u.weight_kg) : "",
    activity_level: u.activity_level ?? "",
    target_weight_kg: u.target_weight_kg != null ? String(u.target_weight_kg) : "",
    allergen_check_enabled: u.allergen_check_enabled ?? false,
    allergens: (u.allergens ?? []).filter((key) => KNOWN_ALLERGEN_KEYS.has(key)),
  };
}

function buildPayload(form: ProfileFormState): ProfileUpdatePayload {
  const payload: ProfileUpdatePayload = {};
  if (form.sex) payload.sex = form.sex as ProfileUpdatePayload["sex"];
  if (form.birth_date) payload.birth_date = form.birth_date;
  if (form.height_cm) payload.height_cm = Number(form.height_cm);
  if (form.weight_kg) payload.weight_kg = Number(form.weight_kg);
  if (form.activity_level) {
    payload.activity_level = form.activity_level as ProfileUpdatePayload["activity_level"];
  }
  if (form.target_weight_kg) payload.target_weight_kg = Number(form.target_weight_kg);
  payload.allergens = [...form.allergens];
  payload.allergen_check_enabled = form.allergen_check_enabled;
  return payload;
}

export function ProfileOnboardingPage() {
  const navigate = useNavigate();
  const { hash } = useLocation();
  const { user, updateProfile, validateSession, logout } = useAuth();
  const [form, setForm] = useState<ProfileFormState>(emptyForm);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    void validateSession();
  }, [validateSession]);

  useEffect(() => {
    if (!user) return;
    setForm(userToForm(user));
  }, [user]);

  const derivedGoalLabel = useMemo(() => {
    const weight = form.weight_kg ? Number(form.weight_kg) : null;
    const target = form.target_weight_kg ? Number(form.target_weight_kg) : null;
    const goal = deriveGoalFromWeights(weight, target);
    return getGoalLabel(goal);
  }, [form.target_weight_kg, form.weight_kg]);

  const handleChange = (event: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
  };

  const toggleAllergen = (key: string) => {
    setForm((prev) => {
      const exists = prev.allergens.includes(key);
      return {
        ...prev,
        allergens: exists ? prev.allergens.filter((item) => item !== key) : [...prev.allergens, key],
      };
    });
  };

  const handleSave = async () => {
    setError(null);
    setSuccess(null);
    setIsSaving(true);
    try {
      await updateProfile(buildPayload(form));
      setSuccess("Профиль обновлен");
      window.setTimeout(() => setSuccess(null), 5000);
    } catch (err) {
      if (axios.isAxiosError(err)) {
        setError(String(err.response?.data?.detail ?? "Не удалось сохранить профиль."));
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Не удалось сохранить профиль.");
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleLogout = useCallback(async () => {
    await logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const avatarFallback =
    user?.first_name?.trim()?.[0] ?? user?.username?.trim()?.[0] ?? user?.email?.trim()?.[0] ?? "U";

  const nutritionTarget = user?.nutrition_target ?? null;

  useEffect(() => {
    if (user && hash === "#additives") document.getElementById("additives")?.scrollIntoView();
  }, [hash, user]);

  if (!user) {
    return <RouteStatus title="Загрузка профиля…" />;
  }

  const curator = user.options?.find(item => item.code === "curator");
  const inputClass =
    "h-12 w-full min-w-0 max-w-full rounded-xl border border-[var(--mm-outline)] bg-mm-paper px-3 text-base";

  return (
    <AppShell activeNav="profile" avatarFallback={avatarFallback} onLogout={handleLogout}>
      <div className="mm-page">
        {user.profile_completed === false ? (
          <Panel className="mb-5">
            <h1 className="text-2xl font-bold tracking-tight">Настройте свой профиль</h1>
            <p className="mt-2 text-on-surface-variant">
              Укажите личные данные и цель, чтобы рассчитать дневную норму калорий и БЖУ.
              Аллергены можно выбрать по желанию.
            </p>
            <a className="mm-button mm-soft mt-4" href="#personal-data">К личным данным</a>
          </Panel>
        ) : (
          <header className="mb-5">
            <h1 className="text-3xl font-bold tracking-tight text-slate-900">Мой профиль</h1>
            <p className="mt-2 text-slate-500">
              {user.first_name || user.username || user.email} · {user.subscription_status}
            </p>
          </header>
        )}
        <div className="grid items-start gap-4 md:grid-cols-[minmax(0,1.65fr)_minmax(268px,1fr)]">
          <section className="min-w-0 space-y-4">
            <details className="group rounded-[18px] bg-mm-paper">
              <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 rounded-2xl p-4 marker:content-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-green-600 [&::-webkit-details-marker]:hidden">
                <span className="font-bold">Тариф и опции</span>
                <span className="flex min-w-0 items-center gap-2 text-sm text-mm-muted">
                  {user.subscription_status}
                  <ChevronDown className="h-4 w-4 shrink-0 group-open:rotate-180" aria-hidden />
                </span>
              </summary>
              <div className="space-y-3 border-t border-slate-100 p-4">
                <Link to="/subscription?tab=plans" state={{ canGoBack: true }} className="mm-button mm-primary">
                  {subscriptionIsFree(user.subscription_plan_code ?? user.subscription_status) ? "Выбрать тариф" : "Сменить тариф"}
                </Link>
                {user.options?.map(item => {
                  const canChoose = item.eligible && item.source !== "manual" && !item.included && !item.grant_id;
                  const action = item.enabled ? "Открыть" : canChoose ? "Подключить" : "Условия";
                  return (
                    <div key={item.code} className="flex flex-wrap items-center justify-between gap-x-4 border-t border-slate-100 pt-2">
                      <div>
                        <p className="font-medium">{item.display_name}</p>
                        <p className="text-sm text-mm-muted">{optionStatus(item)}</p>
                      </div>
                      <Link
                        to={item.enabled ? optionDestination(item.code) : subscriptionOptionUrl(item.code)}
                        state={{ canGoBack: true }}
                        aria-label={`${action} – ${item.display_name}`}
                        className="inline-flex min-h-11 items-center text-sm font-semibold text-primary hover:underline"
                      >
                        {action}
                      </Link>
                    </div>
                  );
                })}
              </div>
            </details>
            <div className="mm-panel">
              <div className="mb-6 flex items-center gap-4">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-mm-soft">
                  <UserRound className="h-6 w-6 text-primary" aria-hidden />
                </div>
                <div>
                  <h2 id="personal-data" tabIndex={-1} className="scroll-mt-24 text-mm-ink">Личная информация</h2>
                  <p className="text-sm text-slate-500">Эти данные нужны для расчёта калорий и БЖУ.</p>
                </div>
              </div>

              <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
                <label className="min-w-0 flex flex-col gap-1">
                  <span className="text-sm font-medium text-slate-600">Пол</span>
                  <select name="sex" value={form.sex} onChange={handleChange} className={inputClass}>
                    <option value="">Не указано</option>
                    <option value="male">Мужской</option>
                    <option value="female">Женский</option>
                  </select>
                </label>

                <label className="min-w-0 flex flex-col gap-1">
                  <span className="text-sm font-medium text-slate-600">Дата рождения</span>
                  <input
                    name="birth_date"
                    type="date"
                    value={form.birth_date}
                    onChange={handleChange}
                    className={`${inputClass} appearance-none`}
                  />
                </label>

                <label className="min-w-0 flex flex-col gap-1">
                  <span className="text-sm font-medium text-slate-600">Рост, см</span>
                  <input
                    name="height_cm"
                    type="number"
                    min={1}
                    inputMode="numeric"
                    placeholder="180"
                    value={form.height_cm}
                    onChange={handleChange}
                    className={inputClass}
                  />
                </label>

                <label className="min-w-0 flex flex-col gap-1">
                  <span className="text-sm font-medium text-slate-600">Актуальный вес, кг</span>
                  <input
                    name="weight_kg"
                    type="number"
                    min={1}
                    step="0.1"
                    inputMode="decimal"
                    placeholder="75"
                    value={form.weight_kg}
                    onChange={handleChange}
                    className={inputClass}
                  />
                </label>

                <label className="min-w-0 flex flex-col gap-1">
                  <span className="text-sm font-medium text-slate-600">Желаемый вес, кг</span>
                  <input
                    name="target_weight_kg"
                    type="number"
                    min={1}
                    step="0.1"
                    inputMode="decimal"
                    placeholder="70"
                    value={form.target_weight_kg}
                    onChange={handleChange}
                    className={inputClass}
                  />
                </label>

                <div className="min-w-0 flex flex-col gap-1 md:col-span-2">
                  <span className="text-sm font-medium text-slate-600">Цель</span>
                  <p className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-medium text-slate-800">
                    {derivedGoalLabel}
                  </p>
                  <p className="text-xs text-slate-500">
                    Определяется автоматически по актуальному и желаемому весу. Обновляется при взвешивании.
                  </p>
                </div>

                <label className="min-w-0 flex flex-col gap-1 md:col-span-2">
                  <span className="text-sm font-medium text-slate-600">Уровень активности</span>
                  <select
                    name="activity_level"
                    value={form.activity_level}
                    onChange={handleChange}
                    className={inputClass}
                  >
                    <option value="">Не указано</option>
                    {Object.keys(activityDetails).map(level => (
                      <option key={level} value={level}>{getActivityLevelLabel(level)}</option>
                    ))}
                  </select>
                  <span className="text-sm text-mm-muted">{activityDetails[form.activity_level]}</span>
                </label>
              </div>
            </div>

            <Panel>
              <Disclosure className="profile-allergens" summary={<span className="flex flex-wrap justify-between gap-2">
                <span>Аллергены</span>
                <span className="flex items-center gap-1 text-sm">{form.allergen_check_enabled ? "Выбрано · " + form.allergens.length : "Выключено"} <ChevronDown size={16} aria-hidden /></span>
              </span>}>
                <p className="mb-3 text-sm text-mm-muted">Бесплатно на любом тарифе. Проверяются только выбранные категории.</p>
                <label className="flex min-h-11 items-center gap-3 font-semibold text-slate-900">
                  <input type="checkbox" className="h-5 w-5 accent-green-700"
                    checked={form.allergen_check_enabled}
                    onChange={event => setForm({ ...form, allergen_check_enabled: event.target.checked })} />
                  Проверять возможные аллергены
                </label>
                <p className="mb-4 mt-2 text-sm text-slate-600">
                  Выбор может раскрывать сведения о здоровье. Он хранится в профиле. MealMentor сравнивает его
                  с составом на сервере и не отправляет список в ИИ. При отключении выбор сохраняется.
                  Фото не исключает скрытые ингредиенты и перекрёстный контакт. Проверяйте этикетку и уточняйте состав.
                </p>
                {form.allergen_check_enabled && !form.allergens.length &&
                  <p className="mb-3 text-sm text-mm-warning">Чтобы проверка началась, выберите хотя бы одну категорию.</p>}
                <div className="grid gap-2 sm:grid-cols-2">
                  {ALLERGEN_OPTIONS.map(({ key, label, Icon }) => {
                    const selected = form.allergens.includes(key);
                    return (
                      <label key={key} className={"flex min-h-11 cursor-pointer items-center gap-2 rounded-xl p-2 text-sm " +
                        (selected ? "bg-mm-soft text-primary" : "bg-mm-bg")}>
                        <input type="checkbox" className="h-5 w-5 shrink-0 accent-[var(--mm-accent)]"
                          checked={selected} onChange={() => toggleAllergen(key)} />
                        <Icon className="shrink-0" size={18} aria-hidden />{label}
                      </label>
                    );
                  })}
                </div>
              </Disclosure>
            </Panel>
            {error ? (
              <div role="alert" className="text-sm text-mm-danger">
                {error}
              </div>
            ) : null}
            {success ? (
              <div role="status" className="text-sm text-primary">
                {success}
              </div>
            ) : null}

            <Button className="w-full" busy={isSaving} onClick={handleSave}>
              {!isSaving && <Save size={18} aria-hidden />}{isSaving ? "Сохраняем…" : "Сохранить"}
            </Button>
          </section>
          <aside className="min-w-0 space-y-4">
            <div className="rounded-[18px] bg-mm-hero p-5 text-white">
              <div className="mb-4 flex items-center gap-3">
                <Target className="h-6 w-6 shrink-0" aria-hidden />
                <h2 className="text-xl font-semibold">Дневная цель</h2>
              </div>

              {nutritionTarget ? (
                <div className="space-y-3 text-sm">
                  <div className="flex min-w-0 justify-between gap-3 border-b border-white/15 py-2">
                    <span className="text-white/90">Калории</span>
                    <span className="font-bold">{formatMealCalories(nutritionTarget.target_calories)} ккал</span>
                  </div>
                  <div className="flex min-w-0 justify-between gap-3 border-b border-white/15 py-2">
                    <span className="text-white/90">Белки</span>
                    <span className="font-bold">{nutritionTarget.target_protein_g} г</span>
                  </div>
                  <div className="flex min-w-0 justify-between gap-3 border-b border-white/15 py-2">
                    <span className="text-white/90">Жиры</span>
                    <span className="font-bold">{nutritionTarget.target_fat_g} г</span>
                  </div>
                  <div className="flex min-w-0 justify-between gap-3 border-b border-white/15 py-2">
                    <span className="text-white/90">Углеводы</span>
                    <span className="font-bold">{nutritionTarget.target_carbs_g} г</span>
                  </div>
                  <div className="flex min-w-0 justify-between gap-3 py-2">
                    <span className="text-white/90">Клетчатка</span>
                    <span className="font-bold">{nutritionTarget.target_fiber_g} г</span>
                  </div>
                </div>
              ) : (
                <div className="space-y-2 text-sm text-white/95">
                  <p className="font-semibold">Дневная цель пока не рассчитана</p>
                  <p>
                    Заполните пол, дату рождения, рост, вес, цель, желаемый вес и уровень активности.
                  </p>
                </div>
              )}
            </div>

            <Panel className="bg-mm-soft">
              <h2 className="mb-2 text-primary">Совет ментора</h2>
              <p className="text-sm leading-relaxed text-slate-600">
                {nutritionTarget
                  ? "На основе ваших данных рассчитана дневная цель по формуле Миффлина-Сан Жеора."
                  : "Заполните профиль, чтобы рассчитать дневную норму калорий и БЖУ."}
              </p>
            </Panel>
            <MyCurators key={user.id} />
            <AdditivesProfileBlock />
            {curator && <Panel className="space-y-3">
              <h2>Для специалистов</h2>
              <p className="text-sm text-mm-muted">Просмотр дневников с согласия их владельцев. Консультации в опцию не входят.</p>
              <Link className="mm-button mm-soft w-full" state={{ canGoBack: true }}
                to={curator.enabled ? optionDestination("curator") : subscriptionOptionUrl("curator")}>
                {curator.enabled ? "Кабинет куратора" : "Стать куратором"}
              </Link>
            </Panel>}
          </aside>
        </div>
      </div>
    </AppShell>
  );
}
