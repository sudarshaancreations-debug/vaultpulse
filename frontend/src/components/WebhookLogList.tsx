"use client";

import React, { useState } from "react";
import { RotateCcw } from "lucide-react";
import type { WebhookDelivery } from "@/lib/api";

interface WebhookLogListProps {
  deliveries: WebhookDelivery[];
  onReplay?: (webhookId: string) => Promise<void>;
}

export function WebhookLogList({ deliveries, onReplay }: WebhookLogListProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [replayingId, setReplayingId] = useState<string | null>(null);

  if (deliveries.length === 0) {
    return (
      <p className="py-6 text-center text-sm text-[#6B7280]">
        No webhook deliveries logged yet.
      </p>
    );
  }

  const handleReplay = async (webhookId: string) => {
    if (!onReplay) return;
    setReplayingId(webhookId);
    try {
      await onReplay(webhookId);
    } finally {
      setReplayingId(null);
    }
  };

  return (
    <ul className="space-y-3">
      {deliveries.map((item) => {
        const isFailed = item.status === "failed" || !item.signature_valid;
        const isExpanded = expandedId === item.webhook_id;

        return (
          <li
            key={`${item.webhook_id}-${item.received_at}`}
            className="liquid-glass-subtle rounded-xl px-4 py-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-medium text-[#1D2129]">
                    {item.event_type}
                  </span>
                  <span className="text-xs text-[#6B7280]">•</span>
                  <span className="font-mono text-xs text-[#6B7280]">
                    {item.memo_uid || "unknown"}
                  </span>
                </div>
                <p className="font-mono text-[11px] text-[#6B7280]">
                  id: {item.webhook_id}
                </p>
              </div>

              <div className="flex items-center gap-2">
                {isFailed ? (
                  <span className="rounded-full bg-[#C83A32] px-2.5 py-0.5 text-[11px] font-medium text-white">
                    {item.signature_valid ? "Failed" : "Rejected"}
                  </span>
                ) : (
                  <span className="rounded-full border border-slate-200 bg-white/80 px-2.5 py-0.5 text-[11px] font-medium text-[#6B7280]">
                    Verified
                  </span>
                )}

                {item.error_message && (
                  <button
                    onClick={() =>
                      setExpandedId(isExpanded ? null : item.webhook_id)
                    }
                    className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-[#6B7280] hover:text-[#1D2129]"
                  >
                    {isExpanded ? "Hide Error" : "Details"}
                  </button>
                )}

                {isFailed && item.signature_valid && onReplay && (
                  <button
                    onClick={() => handleReplay(item.webhook_id)}
                    disabled={replayingId === item.webhook_id}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#D9A44E] bg-[#D9A44E]/15 px-2.5 py-1 text-[11px] font-medium text-[#1D2129] transition hover:bg-[#D9A44E]/25 disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" />
                    {replayingId === item.webhook_id ? "Replaying..." : "Replay"}
                  </button>
                )}

                <span className="font-mono text-[11px] text-[#6B7280]">
                  {new Date(item.received_at).toLocaleTimeString()}
                </span>
              </div>
            </div>

            {isExpanded && item.error_message && (
              <pre className="mt-3 overflow-x-auto rounded-lg border border-[#C83A32]/20 bg-[#C83A32]/5 p-2.5 font-mono text-[11px] text-[#C83A32]">
                {item.error_message}
              </pre>
            )}
          </li>
        );
      })}
    </ul>
  );
}
