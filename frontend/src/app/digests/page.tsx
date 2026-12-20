"use client";

import { useCallback, useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { DigestPreview } from "@/components/DigestPreview";
import { GlassCard } from "@/components/GlassCard";
import { api, type DigestsResponse } from "@/lib/api";

export default function DigestsPage() {
  const [data, setData] = useState<DigestsResponse | null>(null);
  const [preview, setPreview] = useState<{
    content: string;
    memoCount: number;
    posted: boolean;
  } | null>(null);
  const [running, setRunning] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.digests();
      setData(res);
      if (res.runs.length > 0 && !preview) {
        setPreview({
          content: res.runs[0].content,
          memoCount: res.runs[0].memo_count,
          posted: res.runs[0].posted,
        });
      }
    } catch {
      // backend offline
    }
  }, [preview]);

  useEffect(() => {
    void load();
  }, [load]);

  const generate = async (days: number, dryRun: boolean) => {
    setRunning(true);
    try {
      const res = await api.runDigest(days, dryRun);
      setPreview({
        content: res.content || "No memos matched this time window.",
        memoCount: res.memo_count,
        posted: res.posted,
      });
      await load();
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <GlassCard
        title="AI Digest Generator"
        subtitle={`Daily: ${data?.daily_cron ?? "0 21 * * *"} • Weekly: ${data?.weekly_cron ?? "0 20 * * 0"}`}
        action={
          <div className="flex gap-2">
            <button
              onClick={() => generate(1, true)}
              disabled={running}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white/80 px-3.5 py-2 text-xs font-medium text-[#1D2129] transition hover:bg-white disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5 text-[#D9A44E]" />
              Dry-Run (1d)
            </button>
            <button
              onClick={() => generate(1, false)}
              disabled={running}
              className="inline-flex items-center gap-2 rounded-xl border border-[#D9A44E] bg-[#D9A44E] px-3.5 py-2 text-xs font-semibold text-[#1D2129] transition hover:bg-[#D9A44E]/90 disabled:opacity-50"
            >
              Post Daily Digest
            </button>
          </div>
        }
      >
        <DigestPreview
          content={preview?.content ?? ""}
          memoCount={preview?.memoCount}
          posted={preview?.posted}
        />
      </GlassCard>
    </div>
  );
}
