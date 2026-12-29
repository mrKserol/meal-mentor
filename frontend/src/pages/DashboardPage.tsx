import axios from "axios";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { getMe, getMyNutritionTarget } from "../api/authApi";
import { getMyDiary, getMyMealsForDay } from "../api/diaryApi";
import { Plus, Droplet } from "lucide-react";
import { Button, Panel } from "../components/ui";
import { RouteStatus } from "../components/layout/PublicPage";
import { WaterCard } from "../components/dashboard/WaterCard";
import { dayStatus, waterAmounts } from "../components/dashboard/summary";
import type { WebMealDayRow } from "../types/mealsDay";
import { NutritionDiaryCard } from "../components/dashboard/NutritionDiaryCard";
import { RecentMealsCard } from "../components/dashboard/RecentMealsCard";
import { ProfileCard } from "../components/dashboard/ProfileCard";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../hooks/useAuth";
import type { NutritionTarget, User } from "../types/auth";
import type { DiarySnapshot } from "../types/diary";
import { formatMealNutrient } from "../utils/mealFlow";
import { mapTodayMealsToHistory } from "../utils/recentMeals";

const MEAL_MENTOR_ACCESS_TOKEN_KEY = "meal_mentor_access_token";

export function DashboardPage() {
  const navigate = useNavigate();
  const { validateSession, logout } = useAuth();
  const [phase, setPhase] = useState<"loading" | "error" | "ready">("loading");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [profile, setProfile] = useState<User | null>(null);
  const [nutritionTarget, setNutritionTarget] = useState<NutritionTarget | null>(null);
  const [rows, setRows] = useState(new Map<number, WebMealDayRow>());
  const [waterOpen, setWaterOpen] = useState(false);
  const [diarySnapshot, setDiarySnapshot] = useState<DiarySnapshot | null>(null);

  const loadDashboard = useCallback(async () => {
    setPhase("loading");
    setErrorMsg(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        navigate("/login", { replace: true });
        return;
      }
      const token = localStorage.getItem(MEAL_MENTOR_ACCESS_TOKEN_KEY);
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      const [me, diary] = await Promise.all([getMe(token), getMyDiary(token)]);
      setProfile(me);
      setDiarySnapshot(diary);
      // The snapshot includes supplement totals but only the day endpoint flags incomplete meals.
      const days = diary.week.days;
      const date = days[days.length - 1]?.date;
      const details = date && diary.today_meals.length
        ? await getMyMealsForDay(token, date).catch(() => null)
        : null;
      setRows(new Map(details?.items.map(item => [item.id, item])));
      let nt: NutritionTarget | null = me.nutrition_target ?? null;
      if (nt === null || nt === undefined) {
        const envelope = await getMyNutritionTarget(token);
        nt = envelope.nutrition_target;
      }
      setNutritionTarget(nt);
      setPhase("ready");
    } catch (e) {
      if (axios.isAxiosError(e) && e.response?.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      const message =
        axios.isAxiosError(e) && e.response?.data?.detail != null
          ? String(e.response.data.detail)
          : e instanceof Error
            ? e.message
            : "Не удалось загрузить данные";
      setErrorMsg(message);
      setPhase("error");
    }
  }, [navigate, validateSession]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleLogout = useCallback(async () => {
    await logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const greetingName = useMemo(() => {
    return profile?.first_name?.trim() || profile?.username?.trim() || "друг";
  }, [profile]);

  const todayMealsList = useMemo(() => mapTodayMealsToHistory(diarySnapshot), [diarySnapshot]);

  const avatarFallback =
    profile?.first_name?.trim()?.[0] ??
    profile?.username?.trim()?.[0] ??
    profile?.email?.trim()?.[0] ??
    "U";

  if (phase === "loading") return <RouteStatus title="Загружаем дневник…" />;
  if (phase === "error" || !diarySnapshot || !profile) {
    return <RouteStatus title="Не удалось загрузить данные" error={errorMsg || "Проверьте соединение."}
      action={<Button onClick={loadDashboard}>Повторить</Button>} />;
  }

  const status = dayStatus(diarySnapshot, rows);
  const target = nutritionTarget?.target_protein_g;
  const protein = diarySnapshot.today.protein_g;
  const day = diarySnapshot.week.days.slice(-1)[0]?.date;
  const date = new Intl.DateTimeFormat("ru-RU", { weekday: "long", day: "numeric", month: "long" })
    .format(day ? new Date(day + "T12:00:00") : new Date());
  const hint = !nutritionTarget ? "Заполните профиль, чтобы рассчитать цели."
    : !todayMealsList.length ? "Начните с фото блюда или опишите его словами."
    : status !== "complete" ? "Проверьте состав записей в дневнике."
    : target && target > protein ? "До цели по белку ещё " + formatMealNutrient(target - protein) + " г."
    : "В записях " + formatMealNutrient(protein) + " г белка.";
  const plans = "/subscription?tab=plans";
  const tier = profile.subscription_status || profile.subscription_plan_code || "Тарифы";
  const openWater = () => setWaterOpen(true);

  return (
    <AppShell activeNav="home" avatarFallback={avatarFallback} onLogout={handleLogout} onMealSaved={loadDashboard}>
      {({ openAddMeal }) => (
        <div className="mm-page day-page">
          <header className="day-title">
            <div className="min-w-0">
              <h1>Привет, {greetingName}!</h1>
              <p className="text-sm text-mm-muted first-letter:uppercase">{date}</p>
            </div>
            <Link to={plans} state={{ canGoBack: true }} className="mm-button mm-soft">{tier}</Link>
          </header>
          {!profile.profile_completed && <p className="mb-4 text-sm">
            Профиль питания не заполнен полностью. <Link className="text-primary underline" to="/onboarding/profile">Заполнить профиль</Link>
          </p>}
          <div className="day-layout">
            <div className="day-stack">
              <NutritionDiaryCard snapshot={diarySnapshot} target={nutritionTarget} status={status} rows={rows} />
              <div className="day-actions">
                <Button onClick={openAddMeal} aria-haspopup="dialog"><Plus size={19} aria-hidden />Добавить еду</Button>
                <Button className="bg-mm-water text-mm-blue" onClick={openWater} aria-haspopup="dialog">
                  <Droplet size={18} aria-hidden />Вода
                </Button>
              </div>
              <RecentMealsCard items={todayMealsList} rows={rows} />
            </div>
            <div className="day-stack">
              <Panel className="day-mentor">
                <img alt="" src="/meal-mentor-mascot.png" width={120} height={120} />
                <div><h2 className="text-primary">{todayMealsList.length ? "По дневнику" : "Первый приём пищи"}</h2>
                  <p className="mt-1 text-sm">{hint}</p></div>
              </Panel>
              <WaterCard amounts={waterAmounts(diarySnapshot)} open={waterOpen} onOpen={openWater}
                onClose={() => setWaterOpen(false)} onSaved={loadDashboard} />
              <ProfileCard user={profile} />
              <Panel className="day-extra">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <h2>Тариф и опции</h2><b className="text-sm text-primary">{tier}</b>
                </div>
                <Link to={plans} state={{ canGoBack: true }} className="mm-button mm-soft w-full">Сравнить тарифы</Link>
                <Link to="/subscription?tab=options" state={{ canGoBack: true }} className="mm-button mm-quiet w-full">Посмотреть опции</Link>
              </Panel>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
