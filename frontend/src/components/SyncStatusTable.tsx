"use client";

import React from "react";
import { FileText } from "lucide-react";
import type { ConflictItem, SyncRecord } from "@/lib/api";

interface SyncStatusTableProps {
  records: SyncRecord[];
  conflicts?: ConflictItem[];
  selectedConflictId?: string | null;
  onSelectConflict?: (conflict: ConflictItem) => void;
  onResolve?: (
    conflictId: string,
    strategy: "keep_local" | "keep_remote" | "keep_both"
  ) => void;
  resolving?: boolean;
}

export function SyncStatusTable({
  records,
  conflicts = [],
  selectedConflictId,
  onSelectConflict,
  onResolve,
  resolving = false,
}: SyncStatusTableProps) {
  const conflictMap = new Map(conflicts.map((c) => [c.memo_uid, c]));

  if (records.length === 0) {
    return (
      <p className="py-6 text-center text-sm text-[#6B7280]">
        No synced Markdown notes recorded yet. Click Sync Now to populate the ledger.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {records.map((rec) => {
        const fileName = rec.file_path.split("/").pop() ?? `${rec.memo_uid}.md`;
        const isConflict = rec.status === "conflict";
        const conflict = conflictMap.get(rec.memo_uid);

        if (isConflict && conflict) {
          const isSelected = selectedConflictId === conflict.id;
          return (
            <div
              key={rec.memo_uid}
              onClick={() => onSelectConflict?.(conflict)}
              className={`cursor-pointer rounded-xl border p-4 transition ${
                isSelected
                  ? "border-[#D9A44E] bg-[#D9A44E]/10"
                  : "border-[#D9A44E]/50 bg-[#D9A44E]/[0.06] hover:bg-[#D9A44E]/10"
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <FileText className="mt-0.5 h-4 w-4 text-[#D9A44E]" />
                  <div>
                    <p className="text-sm font-semibold text-[#1D2129]">
                      {fileName}
                    </p>
                    <p className="font-mono text-[11px] text-[#6B7280]">
                      {rec.file_path}
                    </p>
                    <p className="mt-1 text-xs text-[#6B7280]">
                      Modified on local and remote simultaneously
                    </p>
                  </div>
                </div>
                <span className="rounded-full bg-[#C83A32] px-2.5 py-0.5 text-[11px] font-medium text-white">
                  Conflict
                </span>
              </div>

              {onResolve && (
                <div className="mt-3 grid grid-cols-2 gap-2.5">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onResolve(conflict.id, "keep_local");
                    }}
                    disabled={resolving}
                    className="rounded-lg border border-slate-300 bg-white/90 py-1.5 text-xs font-medium text-[#1D2129] shadow-sm transition hover:bg-white disabled:opacity-50"
                  >
                    Keep Local
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onResolve(conflict.id, "keep_remote");
                    }}
                    disabled={resolving}
                    className="rounded-lg border border-[#D9A44E] bg-[#D9A44E]/20 py-1.5 text-xs font-medium text-[#1D2129] shadow-sm transition hover:bg-[#D9A44E]/30 disabled:opacity-50"
                  >
                    Keep Remote
                  </button>
                </div>
              )}
            </div>
          );
        }

        return (
          <div
            key={rec.memo_uid}
            className="liquid-glass-subtle flex items-center justify-between gap-3 rounded-xl px-4 py-3"
          >
            <div className="flex min-w-0 items-center gap-3">
              <FileText className="h-4 w-4 shrink-0 text-[#6B7280]" />
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-[#1D2129]">
                  {fileName}
                </p>
                <p className="truncate font-mono text-[11px] text-[#6B7280]">
                  Synced {new Date(rec.last_synced_at).toLocaleTimeString()} • {rec.memo_uid}
                </p>
              </div>
            </div>
            <span className="shrink-0 rounded-full border border-slate-200 bg-white/80 px-2.5 py-0.5 text-[11px] font-medium text-[#6B7280]">
              Synced
            </span>
          </div>
        );
      })}
    </div>
  );
}
