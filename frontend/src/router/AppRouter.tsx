import { Navigate, Route, Routes } from "react-router-dom";

import { AdminRoute } from "../components/AdminRoute";
import { CuratorRoute } from "../components/CuratorRoute";
import { ProtectedRoute } from "../components/ProtectedRoute";
import { AdminPage } from "../pages/AdminPage";
import { AiChatPage } from "../pages/AiChatPage";
import { CuratorPage } from "../pages/CuratorPage";
import { CuratorUserDiaryPage } from "../pages/CuratorUserDiaryPage";
import { DashboardPage } from "../pages/DashboardPage";
import { DiaryPage } from "../pages/DiaryPage";
import { DisclaimerPage } from "../pages/DisclaimerPage";
import { GoogleCallbackPage } from "../pages/GoogleCallbackPage";
import { LegalPage } from "../pages/LegalPage";
import { LoginPage } from "../pages/LoginPage";
import { ProfileOnboardingPage } from "../pages/ProfileOnboardingPage";
import { RegisterPage } from "../pages/RegisterPage";
import { YandexCallbackPage } from "../pages/YandexCallbackPage";

import { SubscriptionPage } from "../pages/SubscriptionPage";

export function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/auth/yandex/callback" element={<YandexCallbackPage />} />
      <Route path="/auth/google/callback" element={<GoogleCallbackPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/privacy" element={<LegalPage kind="privacy" />} />
      <Route path="/terms" element={<LegalPage kind="terms" />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/onboarding/profile" element={<ProfileOnboardingPage />} />
        <Route path="/subscription" element={<SubscriptionPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/diary" element={<DiaryPage />} />
        <Route path="/ai-chat" element={<AiChatPage />} />
        <Route path="/disclaimer" element={<DisclaimerPage />} />
        <Route element={<AdminRoute />}>
          <Route path="/admin" element={<AdminPage />} />
        </Route>
        <Route element={<CuratorRoute />}>
          <Route path="/curator" element={<CuratorPage />} />
          <Route path="/curator/users/:userId" element={<CuratorUserDiaryPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  );
}
