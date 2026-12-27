import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import axios from "axios";

import { getMe, login, loginWithYandex, logout, refreshAccessToken, updateMyProfile } from "../api/authApi";
import { clearSession, getSessionTokens, SESSION_EXPIRED_EVENT, SESSION_KEY, startSession } from "../api/sessionTokens";
import { clearLocalMealDrafts } from "../utils/localMealDrafts";
import { loginWithGoogle, type GoogleCallbackPayload } from "../api/googleAuth";
import type {
  AuthResponse,
  LoginPayload,
  ProfileUpdatePayload,
  User,
  YandexCallbackPayload,
} from "../types/auth";

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<void>;
  loginWithYandex: (payload: YandexCallbackPayload) => Promise<{ isNewUser: boolean; profileCompleted: boolean }>;
  loginWithGoogle: (payload: GoogleCallbackPayload) => Promise<{ isNewUser: boolean; profileCompleted: boolean }>;
  updateProfile: (payload: ProfileUpdatePayload) => Promise<User>;
  logout: () => Promise<void>;
  validateSession: () => Promise<boolean>;
  /** Current access token from storage, if any (after validateSession). */
  getAccessToken: () => string | null;
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function getAccessTokenOrThrow(): string {
  const token = getSessionTokens().accessToken;
  if (!token) throw new Error("Сессия истекла. Войдите снова.");
  return token;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const validateSession = useCallback(async (): Promise<boolean> => {
    const { accessToken, refreshToken, sessionId } = getSessionTokens();
    if (!accessToken && !refreshToken) {
      setUser(null);
      return false;
    }
    try {
      const token = accessToken ?? await refreshAccessToken(null);
      const me = await getMe(token);
      if (getSessionTokens().sessionId !== sessionId) return false;
      setUser(me);
      return true;
    } catch (error) {
      const latest = getSessionTokens();
      if (!latest.sessionId || latest.sessionId !== sessionId) return false;
      if (axios.isAxiosError(error) && error.response?.status === 403) {
        clearSession(true);
        setUser(null);
        return false;
      }
      // A temporary connection failure must not sign out an active account.
      return Boolean(latest.accessToken);
    }
  }, []);

  useEffect(() => {
    const expired = () => setUser(null);
    const storageChanged = (event: StorageEvent) => {
      if (event.key === SESSION_KEY || event.key === null || (event.key === "meal_mentor_access_token" && event.newValue === null)) {
        if (!getSessionTokens().accessToken) setUser(null);
        else if (event.key === SESSION_KEY) { setUser(null); void validateSession(); }
      }
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    window.addEventListener("storage", storageChanged);
    void validateSession().finally(() => setIsLoading(false));
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
      window.removeEventListener("storage", storageChanged);
    };
  }, [validateSession]);

  const loginHandler = useCallback(async (payload: LoginPayload) => {
    const tokens = await login(payload);
    startSession(tokens);
    const me = await getMe(tokens.access_token);
    setUser(me);
  }, []);

  const saveOAuthSession = useCallback(async (tokens: AuthResponse) => {
    startSession(tokens);
    const raw = tokens.user ?? (await getMe(tokens.access_token));
    const me: User = { ...raw, allergens: raw.allergens ?? [] };
    setUser(me);
    return {
      isNewUser: Boolean(tokens.is_new_user),
      profileCompleted: Boolean(tokens.profile_completed ?? me.profile_completed),
    };
  }, []);

  const yandexLoginHandler = useCallback(async (payload: YandexCallbackPayload) => {
    return saveOAuthSession(await loginWithYandex(payload));
  }, [saveOAuthSession]);

  const googleLoginHandler = useCallback(async (payload: GoogleCallbackPayload) => {
    return saveOAuthSession(await loginWithGoogle(payload));
  }, [saveOAuthSession]);

  const updateProfileHandler = useCallback(
    async (payload: ProfileUpdatePayload) => {
      const sessionOk = await validateSession();
      if (!sessionOk) {
        throw new Error("Session expired");
      }
      const accessToken = getAccessTokenOrThrow();
      const updated = await updateMyProfile(accessToken, payload);
      setUser(updated);
      return updated;
    },
    [validateSession],
  );

  const getAccessToken = useCallback((): string | null => getSessionTokens().accessToken, []);

  const logoutHandler = useCallback(async () => {
    const { refreshToken } = getSessionTokens();
    if (user?.id != null) clearLocalMealDrafts(user.id);
    clearSession();
    setUser(null);
    if (refreshToken) {
      try { await logout(refreshToken); } catch { /* local sign-out remains effective */ }
    }
  }, [user?.id]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isLoading,
      login: loginHandler,
      loginWithYandex: yandexLoginHandler,
      loginWithGoogle: googleLoginHandler,
      updateProfile: updateProfileHandler,
      logout: logoutHandler,
      validateSession,
      getAccessToken,
    }),
    [
      getAccessToken,
      isLoading,
      loginHandler,
      logoutHandler,
      yandexLoginHandler,
      googleLoginHandler,
      updateProfileHandler,
      user,
      validateSession,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
