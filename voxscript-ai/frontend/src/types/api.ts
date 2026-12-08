/**
 * Shared TypeScript types that mirror the FastAPI Pydantic schemas.
 * Keep in sync with voxscript-ai/backend/app/schemas/.
 */

// ── Auth ─────────────────────────────────────────────────────────────────────

export interface UserResponse {
  id: string;
  name: string;
  email: string;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserResponse;
}

export interface RegisterRequest {
  name: string;
  email: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

// ── Transcriptions ───────────────────────────────────────────────────────────

export type TranscriptionStatus = "active" | "completed" | "error";
export type TranscriptionLanguage = "en" | "hi" | "hinglish";

export interface TranscriptionResponse {
  id: string;
  user_id: string;
  title: string;
  content: string;
  language: TranscriptionLanguage;
  duration_seconds: number;
  status: TranscriptionStatus;
  created_at: string;
  updated_at: string;
}

export interface PaginatedTranscriptionsResponse {
  items: TranscriptionResponse[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateTranscriptionRequest {
  title: string;
  content: string;
  language: TranscriptionLanguage;
  duration_seconds: number;
}

export interface UpdateTranscriptionRequest {
  title?: string;
  content?: string;
}

export interface LanguageCount {
  language: string;
  count: number;
}

export interface DashboardStatsResponse {
  total_transcriptions: number;
  total_duration_seconds: number;
  total_words: number;
  average_duration_seconds: number;
  languages: LanguageCount[];
  recent: TranscriptionResponse[];
}

// ── Query params ─────────────────────────────────────────────────────────────

export interface TranscriptionListParams {
  page?: number;
  page_size?: number;
  search?: string;
  sort?: "newest" | "oldest";
  date_from?: string;
  date_to?: string;
}

// ── API error shape ───────────────────────────────────────────────────────────

export interface ApiError {
  detail: string | { msg: string; loc: string[] }[];
}
