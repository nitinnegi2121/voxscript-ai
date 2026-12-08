/**
 * Typed API client for the VoxScript AI backend.
 *
 * - All requests attach the Bearer token from localStorage (client-side)
 *   or a passed token (server-side / route handlers).
 * - 401 responses automatically clear the stored token so the auth
 *   store will force a login redirect on the next render.
 * - 422 Pydantic validation errors are normalised into a single string.
 */

import type {
  CreateTranscriptionRequest,
  DashboardStatsResponse,
  LoginRequest,
  PaginatedTranscriptionsResponse,
  RegisterRequest,
  TokenResponse,
  TranscriptionListParams,
  TranscriptionResponse,
  UpdateTranscriptionRequest,
  UserResponse,
} from "@/types/api";

// ── Base URL ──────────────────────────────────────────────────────────────────

const BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ── Token storage key ─────────────────────────────────────────────────────────

export const TOKEN_KEY = "voxscript_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(TOKEN_KEY);
}

// ── Core fetch wrapper ────────────────────────────────────────────────────────

export class ApiRequestError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

async function request<T>(
  path: string,
  options: RequestInit & { token?: string } = {},
): Promise<T> {
  const { token: explicitToken, ...fetchOptions } = options;
  const token = explicitToken ?? getStoredToken();

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(fetchOptions.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE_URL}${path}`, {
    ...fetchOptions,
    headers,
  });

  if (res.status === 401) {
    clearStoredToken();
  }

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail)) {
        message = body.detail
          .map((e: { msg: string }) => e.msg)
          .join("; ");
      }
    } catch {
      // non-JSON error body — keep generic message
    }
    throw new ApiRequestError(res.status, message);
  }

  // 204 No Content
  if (res.status === 204) {
    return undefined as T;
  }

  return res.json() as Promise<T>;
}

// ── Auth ──────────────────────────────────────────────────────────────────────

export const authApi = {
  register(data: RegisterRequest): Promise<TokenResponse> {
    return request<TokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  login(data: LoginRequest): Promise<TokenResponse> {
    return request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  me(): Promise<UserResponse> {
    return request<UserResponse>("/api/auth/me");
  },
};

// ── Transcriptions ────────────────────────────────────────────────────────────

export const transcriptionsApi = {
  list(params: TranscriptionListParams = {}): Promise<PaginatedTranscriptionsResponse> {
    const qs = new URLSearchParams();
    if (params.page)       qs.set("page",       String(params.page));
    if (params.page_size)  qs.set("page_size",   String(params.page_size));
    if (params.search)     qs.set("search",      params.search);
    if (params.sort)       qs.set("sort",        params.sort);
    if (params.date_from)  qs.set("date_from",   params.date_from);
    if (params.date_to)    qs.set("date_to",     params.date_to);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<PaginatedTranscriptionsResponse>(`/api/transcriptions${suffix}`);
  },

  stats(): Promise<DashboardStatsResponse> {
    return request<DashboardStatsResponse>("/api/transcriptions/stats");
  },

  get(id: string): Promise<TranscriptionResponse> {
    return request<TranscriptionResponse>(`/api/transcriptions/${id}`);
  },

  create(data: CreateTranscriptionRequest): Promise<TranscriptionResponse> {
    return request<TranscriptionResponse>("/api/transcriptions", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  update(id: string, data: UpdateTranscriptionRequest): Promise<TranscriptionResponse> {
    return request<TranscriptionResponse>(`/api/transcriptions/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    });
  },

  delete(id: string): Promise<void> {
    return request<void>(`/api/transcriptions/${id}`, { method: "DELETE" });
  },
};
