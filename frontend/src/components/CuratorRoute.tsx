import { RouteStatus } from "./layout/PublicPage";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";

export function CuratorRoute() {
  const { isAuthenticated, isLoading, user } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return <RouteStatus title="Проверка доступа…" />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (!user?.curator_enabled) {
    return <RouteStatus title="Нет доступа" error="Этот раздел доступен только при активном праве куратора."
      action={<Link className="mm-button mm-soft" to="/dashboard">На главную</Link>} />;
  }

  return <Outlet />;
}
