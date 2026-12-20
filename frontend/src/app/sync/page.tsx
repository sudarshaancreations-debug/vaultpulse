"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Folder } from "lucide-react";
import { ConflictDiffPanel } from "@/components/ConflictDiffPanel";
import { GlassCard } from "@/components/GlassCard";
import { SyncStatusTable } from "@/components/SyncStatusTable";
import {
  api,
  type ConflictItem,
  type CustomRule,
  type SyncStatusResponse,
} from "@/lib/api";

export default function SyncPage() {
  const [status, setStatus] = useState<SyncStatusResponse | null>(null);
  const [conflicts, setConflicts] = useState<ConflictItem[]>([]);
  const [selectedConflict, setSelectedConflict] = useState<ConflictItem | null>(null);
  const [rules, setRules] = useState<CustomRule[]>([]);
  const [resolving, setResolving] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, c, r] = await Promise.all([
        api.syncStatus(),
        api.conflicts(),
        api.rules(),
      ]);
      setStatus(s);
      setConflicts(c.conflicts);
      setRules(r.rules);
      setSelectedConflict((prev) => {
        if (c.conflicts.length === 0) return null;
        if (prev) {
          return c.conflicts.find((item) => item.id === prev.id) ?? c.conflicts[0];
        }
        return c.conflicts[0];
      });
    } catch {
      // backend offline
    }
  }, []);

  useEffect(() => {
    void load();
    const onRefresh = () => void load();
    window.addEventListener("memos-pulse:refresh", onRefresh);
    return () => window.removeEventListener("memos-pulse:refresh", onRefresh);
  }, [load]);

  const handleResolve = async (
    conflictId: string,
    strategy: "keep_local" | "keep_remote" | "keep_both"
  ) => {
    setResolving(true);
    try {
      await api.resolveConflict(conflictId, strategy);
      await load();
    } finally {
      setResolving(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-[#1D2129]">
          Bidirectional Vault Sync
        </h2>
        <p className="mt-1 text-sm text-[#6B7280]">
          Two-way Obsidian Markdown synchronization and conflict resolution
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-6">
          <GlassCard
            title="Bidirectional Vault Sync"
            subtitle="Local Folder Sync"
          >
            <div className="mb-4 flex items-center gap-3 rounded-xl border border-slate-200/80 bg-white/70 px-4 py-3">
              <Folder className="h-4 w-4 shrink-0 text-[#D9A44E]" />
              <div className="min-w-0">
                <p className="truncate font-mono text-xs font-medium text-[#1D2129]">
                  {status?.vault_dir ?? "~/Documents/Obsidian/Memos"}
                </p>
                <p className="text-[11px] text-[#6B7280]">
                  Watchdog Active • {status?.records.length ?? 0} memos tracked
                </p>
              </div>
            </div>

            <SyncStatusTable
              records={status?.records ?? []}
              conflicts={conflicts}
              selectedConflictId={selectedConflict?.id ?? null}
              onSelectConflict={setSelectedConflict}
              onResolve={handleResolve}
              resolving={resolving}
            />
          </GlassCard>
        </div>

        <div className="xl:col-span-6">
          <GlassCard
            title="Conflict Diff & Tag Rules"
            subtitle="Conflict inspection and active tag automation workflows"
          >
            <div className="space-y-6">
              <ConflictDiffPanel
                conflict={selectedConflict}
                resolving={resolving}
                onResolve={handleResolve}
              />

              <div className="space-y-3">
                <div>
                  <h3 className="text-sm font-semibold text-[#1D2129]">
                    Active Tag Rules
                  </h3>
                  <p className="text-xs text-[#6B7280]">
                    Automated workflows triggered by #tags in Memos
                  </p>
                </div>

                <div className="space-y-2.5">
                  {rules
                    .filter((r) => r.enabled)
                    .map((rule) => (
                      <div
                        key={rule.id}
                        className="liquid-glass-subtle flex items-center gap-3 rounded-xl px-4 py-3"
                      >
                        <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-mono text-xs font-medium text-[#1D2129]">
                          {rule.tag}
                        </span>
                        <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#6B7280]" />
                        <div className="min-w-0">
                          <p className="text-xs font-semibold text-[#1D2129]">
                            {rule.action_type}
                          </p>
                          <p className="truncate text-[11px] text-[#6B7280]">
                            {rule.description}
                          </p>
                        </div>
                      </div>
                    ))}
                </div>

                <Link
                  href="/rules"
                  className="block w-full rounded-xl border border-dashed border-slate-300 bg-white/50 py-2.5 text-center text-xs font-medium text-[#1D2129] transition hover:border-[#D9A44E] hover:bg-white/80"
                >
                  + Create New Tag Rule
                </Link>
              </div>
            </div>
          </GlassCard>
        </div>
      </div>
    </div>
  );
}
