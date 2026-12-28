import { withAIIntent } from "./aiIntent";
import axios, { type InternalAxiosRequestConfig } from "axios";
import { clearSession, getSessionTokens, sameAccount, saveRefreshedTokens, SessionExpiredError } from "./sessionTokens";

import type {
  AuthResponse,
  LoginPayload,
  MyNutritionTargetEnvelope,
  ProfileUpdatePayload,
  RegisterPayload,
  User,
  YandexCallbackPayload,
} from "../types/auth";

const API_URL = import.meta.env.VITE_API_URL;

if (!API_URL) {
  // Fail fast in development/deploy if env variable was forgotten.
  throw new Error("VITE_API_URL is not defined");
}

/** Axios selects the correct JSON or multipart Content-Type for each payload. */
export const authClient = axios.create({ baseURL: API_URL });

type SessionRequest = InternalAxiosRequestConfig & {
  _mmSessionId?: string;
  _mmSentToken?: string;
  _mmRetried?: boolean;
};

let refreshFlight: { sessionId: string; promise: Promise<string> } | null = null;

/** Shared by all protected API calls and AuthProvider. A Web Lock coordinates rotating refresh tokens across tabs. */
export async function refreshAccessToken(failedAccess: string | null, expectedSessionId?: string): Promise<string> {
  const initial = getSessionTokens();
  const sessionId = expectedSessionId || initial.sessionId;
  if (!sessionId || initial.sessionId !== sessionId) throw new SessionExpiredError();
  if (failedAccess && initial.accessToken && initial.accessToken !== failedAccess) {
    if (!sameAccount(failedAccess, initial.accessToken)) throw new SessionExpiredError();
    return initial.accessToken;
  }
  if (refreshFlight?.sessionId === sessionId) return refreshFlight.promise;

  const perform = async () => {
    const before = getSessionTokens();
    if (before.sessionId !== sessionId) throw new SessionExpiredError();
    if (before.accessToken && before.accessToken !== failedAccess) {
      if (failedAccess && !sameAccount(failedAccess, before.accessToken)) throw new SessionExpiredError();
      return before.accessToken;
    }
    if (!before.refreshToken) {
      clearSession(true);
      throw new SessionExpiredError();
    }
    try {
      const tokens = await refresh(before.refreshToken);
      const latest = getSessionTokens();
      if (latest.sessionId !== sessionId) throw new SessionExpiredError();
      if (latest.refreshToken !== before.refreshToken) {
        if (latest.accessToken && sameAccount(tokens.access_token, latest.accessToken)) return latest.accessToken;
        throw new SessionExpiredError();
      }
      if (before.accessToken && !sameAccount(before.accessToken, tokens.access_token)) throw new SessionExpiredError();
      saveRefreshedTokens(tokens);
      return tokens.access_token;
    } catch (error) {
      const latest = getSessionTokens();
      if (latest.sessionId !== sessionId) throw new SessionExpiredError();
      if (latest.refreshToken !== before.refreshToken && latest.accessToken && sameAccount(before.accessToken, latest.accessToken)) {
        return latest.accessToken;
      }
      if (axios.isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0)) {
        clearSession(true);
        throw new SessionExpiredError();
      }
      // Do not discard valid refresh credentials after a temporary network or server error.
      throw error;
    }
  };
  const pending: Promise<string> = (async () => {
    if (typeof navigator !== "undefined" && navigator.locks) return await navigator.locks.request("mealmentor-refresh", perform);
    return perform();
  })();
  const flight = { sessionId, promise: pending.finally(() => {
    if (refreshFlight === flight) refreshFlight = null;
  }) };
  refreshFlight = flight;
  return flight.promise;
}

authClient.interceptors.request.use((config: SessionRequest) => {
  const header = config.headers.get("Authorization");
  if (typeof header !== "string" || !header.startsWith("Bearer ")) return config;
  const supplied = header.slice(7);
  const session = getSessionTokens();
  if (!session.sessionId || !session.accessToken || !sameAccount(supplied, session.accessToken)
      || (config._mmSessionId && config._mmSessionId !== session.sessionId)) {
    throw new SessionExpiredError();
  }
  config._mmSessionId = session.sessionId;
  config._mmSentToken = session.accessToken;
  config.headers.set("Authorization", `Bearer ${session.accessToken}`);
  return config;
});

authClient.interceptors.response.use(undefined, async (error: unknown) => {
  if (!axios.isAxiosError(error) || error.response?.status !== 401) throw error;
  const config = error.config as SessionRequest | undefined;
  if (!config?._mmSessionId || !config._mmSentToken) throw error; // public login/OAuth/refresh are never retried
  if (config._mmRetried) {
    const session = getSessionTokens();
    if (session.sessionId === config._mmSessionId && session.accessToken === config._mmSentToken) clearSession(true);
    throw new SessionExpiredError();
  }
  // In this API protected 401 responses are issued by authentication dependencies before the handler runs.
  const access = await refreshAccessToken(config._mmSentToken, config._mmSessionId);
  config._mmRetried = true;
  config.headers.set("Authorization", `Bearer ${access}`);
  return authClient.request(config);
});

export const register = async (payload: RegisterPayload): Promise<AuthResponse> => {
  const response = await authClient.post<AuthResponse>("/auth/register", payload);
  return response.data;
};

export const login = async (payload: LoginPayload): Promise<AuthResponse> => {
  const response = await authClient.post<AuthResponse>("/auth/login", payload);
  return response.data;
};

export const loginWithYandex = async (payload: YandexCallbackPayload): Promise<AuthResponse> => {
  const response = await authClient.post<AuthResponse>("/auth/yandex/callback", payload);
  return response.data;
};

export const refresh = async (refreshToken: string): Promise<AuthResponse> => {
  const response = await authClient.post<AuthResponse>("/auth/refresh", {
    refresh_token: refreshToken,
  }, { timeout: 15_000 });
  return response.data;
};

export const logout = async (refreshToken: string): Promise<void> => {
  await authClient.post("/auth/logout", { refresh_token: refreshToken });
};

export const getMe = async (accessToken: string): Promise<User> => {
  const response = await authClient.get<User>("/users/me", {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const me = response.data;
  return { ...me, allergens: me.allergens ?? [] };
};

export const getMyNutritionTarget = async (
  accessToken: string,
  dateYmd?: string,
): Promise<MyNutritionTargetEnvelope> => {
  const response = await authClient.get<MyNutritionTargetEnvelope>("/users/me/nutrition-target", {
    params: dateYmd ? { date: dateYmd } : undefined,
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return response.data;
};

export const updateMyProfile = async (accessToken: string, payload: ProfileUpdatePayload): Promise<User> => {
  const response = await authClient.patch<User>("/users/me/profile", payload, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const me = response.data;
  return { ...me, allergens: me.allergens ?? [] };
};

export interface LabelAnalysisResult {
  text: string;
}

export const analyzeProductLabel = async (
  accessToken: string,
  file: File,
): Promise<LabelAnalysisResult> => {
  const formData = new FormData();
  formData.append("file", file);
  return withAIIntent(accessToken, "label", file, async (id) => {
    const response = await authClient.post<LabelAnalysisResult>("/users/me/analyze-label", formData, {
      headers: { "Idempotency-Key": id, Authorization: `Bearer ${accessToken}` },
    });
    return response.data;
  });
};
