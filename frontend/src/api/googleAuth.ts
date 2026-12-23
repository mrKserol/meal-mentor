import { authClient } from "./authApi";
import type { AuthResponse } from "../types/auth";

const GOOGLE_FLOW_KEY = "meal_mentor_google_oidc";

interface GoogleFlow {
  state: string;
  code_verifier: string;
  link: boolean;
  register: boolean;
}

interface GoogleStartResponse extends Pick<GoogleFlow, "state" | "code_verifier"> {
  authorization_url: string;
}

export async function beginGoogleOIDC({ accessToken, register = false }: { accessToken?: string; register?: boolean } = {}) {
  const options = accessToken ? { headers: { Authorization: `Bearer ${accessToken}` } } : undefined;
  const endpoint = accessToken ? "/auth/google/link/start" : "/auth/google/start";
  const { data } = await authClient.post<GoogleStartResponse>(
    endpoint, accessToken ? undefined : { create_account: register }, options,
  );
  const flow: GoogleFlow = { state: data.state, code_verifier: data.code_verifier, link: Boolean(accessToken), register };
  sessionStorage.setItem(GOOGLE_FLOW_KEY, JSON.stringify(flow));
  window.location.assign(data.authorization_url);
}

export function takeGoogleFlow(): GoogleFlow | null {
  const saved = sessionStorage.getItem(GOOGLE_FLOW_KEY);
  sessionStorage.removeItem(GOOGLE_FLOW_KEY);
  return saved ? JSON.parse(saved) as GoogleFlow : null;
}

export interface GoogleCallbackPayload {
  code: string;
  state: string;
  code_verifier: string;
  timezone: string;
  create_account: boolean;
}

export async function loginWithGoogle(payload: GoogleCallbackPayload): Promise<AuthResponse> {
  const { data } = await authClient.post<AuthResponse>("/auth/google/callback", payload);
  return data;
}

export async function linkGoogle(payload: GoogleCallbackPayload, accessToken: string): Promise<void> {
  await authClient.post("/auth/google/link", payload, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}
