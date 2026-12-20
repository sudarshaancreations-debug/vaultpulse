"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Sparkles } from "lucide-react";
import { DigestPreview } from "@/components/DigestPreview";
import { GlassCard } from "@/components/GlassCard";
import { WebhookLogList } from "@/components/WebhookLogList";
import {
  api,
  connectEventsSocket,
  type HealthResponse,
  type SyncStatusResponse,
  type WebhookDelivery,
} from "@/lib/api";

export default function OverviewPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [sync, setSync] = useState<SyncStatusResponse | null>(null);
  const [deliveries, setDeliveries] = useState<WebhookDelivery[]>([]);
  const [digestPreview, setDigestPreview] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setError(null);
      const [h, s, w] = await Promise.all([
        api.health(),
        api.syncStatus(),
        api.webhookLogs(),
      ]);
      setHealth(h);
      setSync(s);
      setDeliveries(w.deliveries.slice(0, 6));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const onRefresh = () => void refresh();
    window.addEventListener("memos-pulse:refresh", onRefresh);
    const ws = connectEventsSocket(() => {
      void refresh();
    });
    return () => {
      window.removeEventListener("memos-pulse:refresh", onRefresh);
      ws?.close();
    };
  }, [refresh]);

  const handleSync = async () => {
    setBusy("sync");
    try {
      await api.runSync();
      await refresh();
    } finally {
      setBusy(null);
    }
  };

  const handleDryDigest = async () => {
    setBusy("digest");
    try {
      const res = await api.runDigest(1, true);
      setDigestPreview(res.content || "No recent memos in the last 24 hours.");
    } finally {
      setBusy(null);
    }
  };

  const handleReplay = async (webhookId: string) => {
    await api.replayWebhook(webhookId);
    await refresh();
  };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <GlassCard title="Engine Status" subtitle="Local API & Scheduler">
          <div className="space-y-1">
            <p className="text-2xl font-semibold text-[#1D2129]">
              {health ? `v${health.version}` : error ? "Offline" : "Loading..."}
            </p>
            <p className="truncate font-mono text-xs text-[#6B7280]">
              {health?.memos_url ?? "http://127.0.0.1:5230"}
            </p>
          </div>
        </GlassCard>

        <GlassCard title="Tracked Vault Notes" subtitle="SQLite Sync Ledger">
          <div className="space-y-1">
            <p className="text-2xl font-semibold text-[#1D2129]">
              {sync?.records.length ?? 0}
            </p>
            <p className="truncate font-mono text-xs text-[#6B7280]">
              {sync?.vault_dir ?? "Vault not configured"}
            </p>
          </div>
        </GlassCard>

        <GlassCard title="Quick Actions" subtitle="On-Demand Triggers">
          <div className="flex flex-wrap gap-2.5">
            <button
              onClick={handleSync}
              disabled={busy !== null}
              className="inline-flex items-center gap-2 rounded-xl border border-[#D9A44E] bg-[#D9A44E]/20 px-3.5 py-2 text-xs font-medium text-[#1D2129] transition hover:bg-[#D9A44E]/30 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5 text-[#D9A44E]" />
              {busy === "sync" ? "Syncing..." : "Sync Vault"}
            </button>
            <button
              onClick={handleDryDigest}
              disabled={busy !== null}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white/80 px-3.5 py-2 text-xs font-medium text-[#1D2129] transition hover:bg-white disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5 text-[#D9A44E]" />
              {busy === "digest" ? "Generating..." : "Daily Digest"}
            </button>
          </div>
        </GlassCard>
      </div>

      {digestPreview && (
        <GlassCard title="Latest Digest Preview" subtitle="Dry-run output">
          <DigestPreview content={digestPreview} posted={false} />
        </GlassCard>
      )}

      <GlassCard
        title="Recent Webhook Deliveries"
        subtitle="Standard Webhooks HMAC-SHA256 verified feed & dead-letter replay"
      >
        <WebhookLogList deliveries={deliveries} onReplay={handleReplay} />
      </GlassCard>
    </div>
  );
}
