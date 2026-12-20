export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8788";

export interface HealthResponse {
  status: string;
  version: string;
  memos_url: string;
  vault_dir: string;
  llm_provider: string;
}

export interface SyncRecord {
  memo_uid: string;
  memo_name: string;
  file_path: string;
  last_content_hash: string;
  last_memo_update: string;
  last_file_mtime: number;
  last_synced_at: string;
  status: string;
  conflict_path: string;
  error_message: string;
  local_content?: string;
  remote_content?: string;
  local_updated_at?: string;
  remote_updated_at?: string;
}

export interface SyncReport {
  pulled: number;
  pushed: number;
  created_remote: number;
  created_local: number;
  conflicts_detected: number;
  attachments_synced?: number;
  unchanged: number;
}

export interface SyncStatusResponse {
  vault_dir: string;
  records: SyncRecord[];
  last_report: SyncReport | null;
}

export interface ConflictItem {
  id: string;
  memo_uid: string;
  memo_name: string;
  file_path: string;
  conflict_path: string;
  local_content: string;
  remote_content: string;
  local_updated_at: string;
  remote_updated_at: string;
}

export interface DigestRun {
  id: number;
  days: number;
  memo_count: number;
  posted: boolean;
  created_uid: string;
  content: string;
  created_at: string;
}

export interface DigestsResponse {
  daily_cron: string;
  weekly_cron: string;
  runs: DigestRun[];
}

export interface DigestRunResult {
  memo_count: number;
  space_count: number;
  posted: boolean;
  content: string;
  created_uid: string | null;
}

export interface WebhookDelivery {
  webhook_id: string;
  event_type: string;
  memo_uid: string;
  status: string;
  signature_valid: boolean;
  results: Array<Record<string, unknown>>;
  payload?: Record<string, unknown>;
  error_message?: string;
  received_at: string;
}

export interface CustomRule {
  id: number;
  tag: string;
  action_type: "url_summary" | "todo_export" | "webhook_forward" | "append_tag";
  description: string;
  config: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
}

export interface PulseEvent {
  type: "webhook" | "sync" | "digest";
  data: Record<string, unknown>;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`API ${path} failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetchJson<HealthResponse>("/api/health"),
  syncStatus: () => fetchJson<SyncStatusResponse>("/api/sync/status"),
  runSync: () => fetchJson<SyncReport>("/api/sync/run", { method: "POST" }),
  conflicts: () => fetchJson<{ conflicts: ConflictItem[] }>("/api/sync/conflicts"),
  resolveConflict: (
    conflictId: string,
    strategy: "keep_local" | "keep_remote" | "keep_both"
  ) =>
    fetchJson<SyncRecord>(`/api/sync/conflicts/${conflictId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ strategy }),
    }),
  digests: () => fetchJson<DigestsResponse>("/api/digests"),
  runDigest: (days = 1, dryRun = false) =>
    fetchJson<DigestRunResult>(
      `/api/digests/run?days=${days}&dry_run=${dryRun}`,
      { method: "POST" }
    ),
  webhookLogs: () =>
    fetchJson<{ deliveries: WebhookDelivery[] }>("/api/webhooks/logs"),
  replayWebhook: (webhookId: string) =>
    fetchJson<Record<string, unknown>>(
      `/api/webhooks/${encodeURIComponent(webhookId)}/replay`,
      { method: "POST" }
    ),
  rules: () => fetchJson<{ rules: CustomRule[] }>("/api/rules"),
  createRule: (payload: {
    tag: string;
    action_type: CustomRule["action_type"];
    description: string;
    config?: Record<string, unknown>;
    enabled?: boolean;
  }) =>
    fetchJson<{ rule: CustomRule }>("/api/rules", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateRule: (
    ruleId: number,
    payload: Partial<Pick<CustomRule, "tag" | "action_type" | "description" | "config" | "enabled">>
  ) =>
    fetchJson<{ rule: CustomRule }>(`/api/rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteRule: (ruleId: number) =>
    fetchJson<{ deleted: number }>(`/api/rules/${ruleId}`, {
      method: "DELETE",
    }),
  testRule: (content: string) =>
    fetchJson<{ outcomes: Array<Record<string, unknown>> }>("/api/rules/test", {
      method: "POST",
      body: JSON.stringify({ content }),
    }),
};

export function connectEventsSocket(
  onEvent: (event: PulseEvent) => void
): WebSocket | null {
  if (typeof window === "undefined") return null;
  const wsUrl = API_BASE.replace(/^http/, "ws") + "/ws/events";
  const ws = new WebSocket(wsUrl);
  ws.onmessage = (msg) => {
    try {
      const parsed = JSON.parse(msg.data) as PulseEvent;
      onEvent(parsed);
    } catch {
      // ignore malformed frames
    }
  };
  return ws;
}
