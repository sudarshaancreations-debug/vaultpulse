"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { GlassCard } from "@/components/GlassCard";
import { WebhookLogList } from "@/components/WebhookLogList";
import {
  api,
  connectEventsSocket,
  type CustomRule,
  type WebhookDelivery,
} from "@/lib/api";

export default function RulesPage() {
  const [rules, setRules] = useState<CustomRule[]>([]);
  const [deliveries, setDeliveries] = useState<WebhookDelivery[]>([]);
  const [modalOpen, setModalOpen] = useState(false);

  const [tag, setTag] = useState("#reading");
  const [actionType, setActionType] =
    useState<CustomRule["action_type"]>("append_tag");
  const [description, setDescription] = useState("");
  const [configValue, setConfigValue] = useState("#inbox");

  const [sampleText, setSampleText] = useState(
    "Review https://usememos.com #clip"
  );
  const [testResult, setTestResult] = useState<string>("");

  const load = useCallback(async () => {
    try {
      const [r, w] = await Promise.all([api.rules(), api.webhookLogs()]);
      setRules(r.rules);
      setDeliveries(w.deliveries);
    } catch {
      // backend offline
    }
  }, []);

  useEffect(() => {
    void load();
    const ws = connectEventsSocket(() => {
      void load();
    });
    return () => ws?.close();
  }, [load]);

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    const config =
      actionType === "append_tag"
        ? { tag: configValue }
        : actionType === "webhook_forward"
        ? { url: configValue }
        : {};
    await api.createRule({
      tag,
      action_type: actionType,
      description: description || `Custom ${actionType} workflow for ${tag}`,
      config,
      enabled: true,
    });
    setModalOpen(false);
    setDescription("");
    await load();
  };

  const handleToggle = async (rule: CustomRule) => {
    await api.updateRule(rule.id, { enabled: !rule.enabled });
    await load();
  };

  const handleDelete = async (ruleId: number) => {
    await api.deleteRule(ruleId);
    await load();
  };

  const handleReplay = async (webhookId: string) => {
    await api.replayWebhook(webhookId);
    await load();
  };

  const handleTestRule = async () => {
    const res = await api.testRule(sampleText);
    setTestResult(JSON.stringify(res.outcomes, null, 2));
  };

  return (
    <div className="space-y-6">
      <GlassCard
        title="Custom Tag Rules"
        subtitle="Create, toggle, and test automated #tag workflows"
        action={
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#D9A44E] bg-[#D9A44E] px-3.5 py-2 text-xs font-semibold text-[#1D2129] shadow-sm transition hover:bg-[#D9A44E]/90"
          >
            <Plus className="h-3.5 w-3.5" />
            Create New Tag Rule
          </button>
        }
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {rules.map((rule) => (
            <div
              key={rule.id}
              className="liquid-glass-subtle flex flex-col justify-between rounded-xl p-4"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="rounded-lg border border-[#D9A44E]/45 bg-[#D9A44E]/15 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#1D2129]">
                    {rule.tag}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleToggle(rule)}
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition ${
                        rule.enabled
                          ? "border border-[#D9A44E] bg-[#D9A44E]/20 text-[#1D2129]"
                          : "border border-slate-300 bg-slate-100 text-[#6B7280]"
                      }`}
                    >
                      {rule.enabled ? "Enabled" : "Paused"}
                    </button>
                    <button
                      onClick={() => handleDelete(rule.id)}
                      aria-label={`Delete rule ${rule.tag}`}
                      className="rounded-lg p-1 text-[#6B7280] hover:bg-slate-200/70 hover:text-[#C83A32]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                <p className="mt-2 font-mono text-xs font-medium text-[#1D2129]">
                  {rule.action_type}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#6B7280]">
                  {rule.description}
                </p>
              </div>
            </div>
          ))}
        </div>

        <div className="mt-6 rounded-xl border border-slate-200/80 bg-white/60 p-4">
          <p className="mb-2 text-xs font-semibold text-[#1D2129]">
            Test Rules Against Sample Memo
          </p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              value={sampleText}
              onChange={(e) => setSampleText(e.target.value)}
              className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 font-mono text-xs text-[#1D2129] outline-none focus:border-[#D9A44E]"
              placeholder="Paste sample memo markdown with #tags..."
            />
            <button
              onClick={handleTestRule}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-[#1D2129] hover:bg-slate-50"
            >
              Test Rule
            </button>
          </div>
          {testResult && (
            <pre className="mt-3 overflow-x-auto rounded-lg border border-slate-200 bg-white/90 p-3 font-mono text-[11px] text-[#1D2129]">
              {testResult}
            </pre>
          )}
        </div>
      </GlassCard>

      <GlassCard
        title="Webhook Delivery Log & Dead-Letter Replay"
        subtitle="Verified, rejected, and failed Standard Webhooks deliveries"
      >
        <WebhookLogList deliveries={deliveries} onReplay={handleReplay} />
      </GlassCard>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-200/45 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleCreateRule}
            className="liquid-glass w-full max-w-md space-y-4 rounded-2xl p-6"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-[#1D2129]">
                Create New Tag Rule
              </h3>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-[#6B7280] hover:text-[#1D2129]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-[#1D2129]">
                Trigger Tag
              </label>
              <input
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                required
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 font-mono text-xs text-[#1D2129] outline-none focus:border-[#D9A44E]"
                placeholder="#reading"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-[#1D2129]">
                Action Type
              </label>
              <select
                value={actionType}
                onChange={(e) =>
                  setActionType(e.target.value as CustomRule["action_type"])
                }
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-[#1D2129] outline-none focus:border-[#D9A44E]"
              >
                <option value="append_tag">append_tag</option>
                <option value="url_summary">url_summary</option>
                <option value="todo_export">todo_export</option>
                <option value="webhook_forward">webhook_forward</option>
              </select>
            </div>

            {(actionType === "append_tag" ||
              actionType === "webhook_forward") && (
              <div className="space-y-1">
                <label className="text-xs font-medium text-[#1D2129]">
                  {actionType === "append_tag"
                    ? "Tag to Append"
                    : "Forward Webhook URL"}
                </label>
                <input
                  value={configValue}
                  onChange={(e) => setConfigValue(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 font-mono text-xs text-[#1D2129] outline-none focus:border-[#D9A44E]"
                />
              </div>
            )}

            <div className="space-y-1">
              <label className="text-xs font-medium text-[#1D2129]">
                Description
              </label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-[#1D2129] outline-none focus:border-[#D9A44E]"
                placeholder="Describe what this workflow does..."
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-[#6B7280]"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-xl border border-[#D9A44E] bg-[#D9A44E] px-4 py-2 text-xs font-semibold text-[#1D2129]"
              >
                Save Rule
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
