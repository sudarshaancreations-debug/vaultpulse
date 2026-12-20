"use client";

import React from "react";
import type { ConflictItem } from "@/lib/api";

interface ConflictDiffPanelProps {
  conflict: ConflictItem | null;
  resolving: boolean;
  onResolve: (
    conflictId: string,
    strategy: "keep_local" | "keep_remote" | "keep_both"
  ) => void;
}

export function ConflictDiffPanel({
  conflict,
  resolving,
  onResolve,
}: ConflictDiffPanelProps) {
  if (!conflict) {
    return (
      <div className="rounded-xl border border-slate-200/80 bg-white/50 p-5 text-center text-xs text-[#6B7280]">
        No active sync conflicts. Local and remote memos are in sync.
      </div>
    );
  }

  const fileName = conflict.file_path.split("/").pop() ?? conflict.memo_uid;

  return (
    <div className="space-y-4 rounded-xl border border-slate-200/90 bg-white/65 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-[#1D2129]">
          Conflict Diff: <span className="font-mono">{fileName}</span>
        </p>
        <span className="rounded-full bg-[#C83A32] px-2.5 py-0.5 text-[11px] font-medium text-white">
          Conflict
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-slate-200/90 bg-white/80 p-3">
          <p className="mb-2 font-mono text-[11px] text-[#6B7280]">
            Local • {conflict.local_updated_at ? new Date(conflict.local_updated_at).toLocaleTimeString() : "edited"}
          </p>
          <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-[#1D2129]">
            {conflict.local_content || "(empty)"}
          </pre>
        </div>

        <div className="rounded-xl border border-slate-200/90 bg-white/80 p-3">
          <p className="mb-2 font-mono text-[11px] text-[#6B7280]">
            Remote • {conflict.remote_updated_at ? new Date(conflict.remote_updated_at).toLocaleTimeString() : "edited"}
          </p>
          <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-[#1D2129]">
            {conflict.remote_content || "(empty)"}
          </pre>
        </div>
      </div>

      <p className="text-[11px] text-[#6B7280]">
        Resolving will apply the chosen version or keep both as separate memos.
      </p>

      <div className="flex flex-wrap gap-2">
        <button
          onClick={() => onResolve(conflict.id, "keep_local")}
          disabled={resolving}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-[#1D2129] shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
        >
          Keep Local
        </button>
        <button
          onClick={() => onResolve(conflict.id, "keep_remote")}
          disabled={resolving}
          className="rounded-lg border border-[#D9A44E] bg-[#D9A44E]/15 px-3 py-1.5 text-xs font-medium text-[#1D2129] shadow-sm transition hover:bg-[#D9A44E]/25 disabled:opacity-50"
        >
          Keep Remote
        </button>
        <button
          onClick={() => onResolve(conflict.id, "keep_both")}
          disabled={resolving}
          className="rounded-lg border border-slate-200 bg-slate-100/80 px-3 py-1.5 text-xs font-medium text-[#6B7280] transition hover:bg-slate-200/70 disabled:opacity-50"
        >
          Keep Both
        </button>
      </div>
    </div>
  );
}
