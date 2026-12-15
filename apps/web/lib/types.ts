export type Decision = "block" | "review_required" | "insufficient_evidence" | "safe_under_tested_conditions";
export type Role = "owner" | "admin" | "developer" | "reviewer" | "billing" | "viewer";

export interface Me {
  user: { id: string; email: string; name: string; email_verified: boolean };
  csrf_token: string;
  organizations: { slug: string; name: string; role: Role }[];
}

export interface RunRow {
  id: string; run_id: string; project: string; release: string | null; commit: string | null;
  decision: Decision; summary: { cases: number; executions: number; by_classification: Record<string, number> };
  codevow_version: string; created_at: string;
}

export interface Finding {
  id: string; classification: string; severity: string; sdk_version: string; signature: string;
  case_ids: string[]; cause: string; representative: string; observation_key: string;
  reproducible: boolean | null; repeat_signatures: string[]; reduced: unknown;
  reduction: { steps?: number; executions?: number; budget_exhausted?: boolean; valid_under?: string };
  reduced_outcomes: Record<string, Outcome>; regression_test: string;
  regression_verification: Record<string, boolean>; regression_reproduces?: boolean | null;
  explanation: string; exception_reason: string;
}

export interface Outcome {
  kind: "ok" | "error" | "timeout" | "crash";
  observations?: Record<string, unknown>;
  error?: { type?: string; message?: string; signature?: string; traceback?: string };
  duration_ms?: number;
}

export interface Paged<T> { items: T[]; total: number; limit: number; offset: number }
