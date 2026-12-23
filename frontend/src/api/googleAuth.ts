import { authClient } from "./authApi";
import type { AuthResponse } from "../types/auth";

const GOOGLE_FLOW_KEY = "meal_mentor_google_oidc";

interface GoogleFlow {
  state: string;
  code_verifier: string;
}

interface GoogleStartResponse extends GoogleFlow {
  authorization_url: string;
}

export async function beginGoogleOIDC() {
  const { data } = await authClient.post<GoogleStartResponse>("/auth/google/start");
  const flow: GoogleFlow = { state: data.state, code_verifier: data.code_verifier };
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
}

export async function loginWithGoogle(payload: GoogleCallbackPayload): Promise<AuthResponse> {
  const { data } = await authClient.post<AuthResponse>("/auth/google/callback", payload);
  return data;
}
