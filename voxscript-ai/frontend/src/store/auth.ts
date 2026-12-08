"use client";

/**
 * Auth store (Zustand + persist).
 *
 * Holds the JWT and the authenticated user profile. The token is
 * mirrored into localStorage both by zustand/persist and by the
 * api-client (same key) so fetch calls can pick it up from anywhere.
 */
import { create } from "zustand";
import { persist } from "zustand/middleware";

import {
  authApi,
  clearStoredToken,
  setStoredToken,
} from "@/lib/api-client";
import type {
  LoginRequest,
  RegisterRequest,
  TokenResponse,
  UserResponse,
} from "@/types/api";

interface AuthState {
  token: string | null;
  user: UserResponse | null;
  status: "idle" | "loading" | "authenticated" | "unauthenticated";
  error: string | null;

  register: (data: RegisterRequest) => Promise<boolean>;
  login: (data: LoginRequest) => Promise<boolean>;
  logout: () => void;
  refreshUser: () => Promise<void>;
  clearError: () => void;
}

function _applyTokenResponse(
  set: (partial: Partial<AuthState>) => void,
  res: TokenResponse,
): void {
  setStoredToken(res.access_token);
  set({
    token: res.access_token,
    user: res.user,
    status: "authenticated",
    error: null,
  });
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      token: null,
      user: null,
      status: "idle",
      error: null,

      register: async (data) => {
        set({ status: "loading", error: null });
        try {
          const res = await authApi.register(data);
          _applyTokenResponse(set, res);
          return true;
        } catch (err) {
          set({ status: "unauthenticated", error: (err as Error).message });
          return false;
        }
      },

      login: async (data) => {
        set({ status: "loading", error: null });
        try {
          const res = await authApi.login(data);
          _applyTokenResponse(set, res);
          return true;
        } catch (err) {
          set({ status: "unauthenticated", error: (err as Error).message });
          return false;
        }
      },

      logout: () => {
        clearStoredToken();
        set({ token: null, user: null, status: "unauthenticated", error: null });
      },

      refreshUser: async () => {
        const { token } = get();
        if (!token) {
          set({ status: "unauthenticated" });
          return;
        }
        try {
          const user = await authApi.me();
          set({ user, status: "authenticated" });
        } catch {
          clearStoredToken();
          set({ token: null, user: null, status: "unauthenticated" });
        }
      },

      clearError: () => set({ error: null }),
    }),
    {
      name: "voxscript-auth",
      partialize: (s) => ({ token: s.token, user: s.user }),
      onRehydrateStorage: () => (state) => {
        // Re-mirror the token into the plain key the api-client reads,
        // so fetches work immediately after a page reload.
        if (state?.token) {
          setStoredToken(state.token);
        } else {
          clearStoredToken();
        }
      },
    },
  ),
);
