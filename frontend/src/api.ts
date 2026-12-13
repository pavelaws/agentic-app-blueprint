// Thin client for the FastAPI backend. Same-origin in production, proxied by Vite in dev.

export type InputSpec = {
  id: string;
  label: string;
  formats: string[];
  required: boolean;
  role: "source" | "template";
};

export type Application = {
  id: string;
  name: string;
  version: string;
  description: string;
  inputs: InputSpec[];
  workflow: string[];
  human_approval: string;
  confidence_threshold: number;
};

export type Mapping = {
  target: string;
  source: string | null;
  value: string | number | null;
  confidence: number;
  rationale: string;
  status: string;
};

export type Review = {
  review_items: { target: string; reasons: string[] }[];
  issues: string[];
  mappings: Mapping[];
  confidence_threshold: number;
};

export type SessionStatus = "running" | "awaiting_review" | "completed" | "rejected" | "failed";

export type Session = {
  id: string;
  app_id: string;
  owner: string;
  status: SessionStatus;
  created_at: number;
  review: Review | null;
  has_output: boolean;
  error: string | null;
};

export type WorkflowEvent = { type: string; node?: string; error?: string; status?: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { credentials: "same-origin", ...init });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed with status ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  me: () => request<{ user: string }>("/api/me"),
  applications: () => request<Application[]>("/api/applications"),
  sessions: () => request<Session[]>("/api/sessions"),
  session: (id: string) => request<Session>(`/api/sessions/${id}`),
  start: (appId: string, files: Record<string, File>) => {
    const form = new FormData();
    Object.entries(files).forEach(([id, file]) => form.append(id, file));
    return request<{ session_id: string }>(`/api/applications/${appId}/sessions`, {
      method: "POST",
      body: form,
    });
  },
  review: (id: string, approved: boolean, edits: Record<string, string>, comment: string) =>
    request<{ status: string }>(`/api/sessions/${id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approved, edits, comment }),
    }),
  outputUrl: (id: string) => `/api/sessions/${id}/output`,
  events: (id: string) => new EventSource(`/api/sessions/${id}/events`),
};
