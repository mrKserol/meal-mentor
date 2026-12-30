import { AppShell } from "./layout/AppShell";
import { subscriptionOptionUrl } from "../utils/addons";
import { getSessionTokens, tokenSubject } from "../api/sessionTokens";
import { RouteStatus } from "./layout/PublicPage";
import { Link, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";

export function CuratorRoute() {
  const { isAuthenticated, isLoading, user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  if (isLoading) {
    return <RouteStatus title="Проверка доступа…" />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (!user?.curator_enabled) {
    return <RouteStatus title="Нет доступа" error="Этот раздел доступен только при активном праве куратора."
      action={<div className="flex flex-wrap justify-center gap-2">
        <Link className="mm-button mm-primary" to={subscriptionOptionUrl("curator")} state={{canGoBack: true}}>Условия для куратора</Link>
        <Link className="mm-button mm-soft" to="/onboarding/profile">Мой профиль</Link>
      </div>} />;
  }

  const session = getSessionTokens();
  if (!session.sessionId || tokenSubject(session.accessToken) !== String(user.id)) {
    return <RouteStatus title="Сессия изменилась" error="Откройте кабинет заново."
      action={<Link className="mm-button mm-soft" to="/onboarding/profile">Мой профиль</Link>}/>;
  }
  return <AppShell activeNav="curator" showMobileFab={false}
    avatarFallback={(user.first_name || user.username || user.email || "U").trim()[0]}
    onLogout={async () => { await logout(); navigate("/login", {replace: true}); }}>
    <Outlet key={user.id + "/" + session.sessionId}/>
  </AppShell>;
}
