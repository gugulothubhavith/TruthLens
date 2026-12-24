export type RunKind = "claim" | "link" | "text" | "image" | "batch";
export type RunState = "queued" | "running" | "cancelling" | "completed" | "failed" | "canceled";

export interface Person {
  id: string;
  email: string;
  name: string;
  active: boolean;
  admin?: boolean;
  created_at?: number;
}

export interface Case {
  id: string;
  title: string;
  notes: string;
  owner_id: string;
  can_manage: boolean;
  archived: boolean;
  updated_at: number;
}

export interface Run {
  id: string;
  case_id: string;
  author_id: string;
  label: string;
  kind: RunKind | "import";
  state: RunState;
  cursor: number;
  stage: string;
  attempt: number;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
}

export interface RunEvent {
  seq: number;
  at: number;
  type: string;
  stage: string;
  message: string;
  details: Record<string, unknown>;
}

export interface Capture {
  id?: string;
  url: string;
  captured_text?: string;
}

export interface Citation {
  id: string;
  source_id?: string;
  offset?: number;
  length?: number;
  title: string;
  url: string;
  domain: string;
  captured_at: number;
  excerpt: string;
  stance: string;
  method: string;
  source_kind?: string;
}

export interface Finding {
  claim: string;
  verdict: string;
  summary: string;
  citations: string[];
  sources?: Capture[];
  limitations: string[];
  comparison?: string;
  discovery?: string;
  research_stop?: string;
  coverage: { candidates: number; documents: number; passages: number; publishers: number; failed_sources: number;
    pages_searched?: number; supporting_publishers?: number; contradicting_publishers?: number };
}

export interface Report {
  title: string;
  kind?: RunKind | "import";
  verdict: string;
  summary: string;
  findings: Finding[];
  citations: Citation[];
  mode?: string;
  limitations?: string[];
  coverage?: { identified_claims: number; checked_claims: number; unchecked_claims: number; reviewed_claims?: number };
  unchecked_claims?: string[];
  original?: { url: string; domain: string; title: string; published_at?: string };
  legacy?: Record<string, unknown>;
  image?: { format: string; width: number; height: number; markers: string[]; diff_score: number;
            preview_id: string; original_id: string; credentials?: { status: string }; ai_observation?: string };
  transcript?: string;
  language?: Record<string, unknown>;
  language_signals?: Record<string, unknown>;
  source_profile?: Record<string, unknown>;
  items?: Report[];
}

export interface CaseView {
  case: Case;
  members: Person[];
  runs: Run[];
}

interface ProviderStatus {
  state: string;
  last_signal?: number;
  last_outcome?: string;
  model?: string;
}

export interface ServiceStatus {
  worker: { state: string; last_signal: number | null };
  searchgrid: ProviderStatus;
  nvidia: ProviderStatus;
  queue?: Record<string, number>;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch("/api/workspace" + path, {
    cache: "no-store", credentials: "same-origin", ...options,
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => ({})) as { detail?: string | { msg: string }[] };
    const text = Array.isArray(failure.detail) ? failure.detail[0]?.msg : failure.detail;
    throw new ApiError(text || `The workspace returned HTTP ${response.status}.`, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function send<T>(path: string, method: "POST" | "PATCH" | "PUT", payload: unknown) {
  return api<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

export function events(runId: string, cursor: number): EventSource {
  return new EventSource(`/api/workspace/runs/${encodeURIComponent(runId)}/events?after=${cursor}`);
}

export function endpoint(path: string): string { return "/api/workspace" + path; }
