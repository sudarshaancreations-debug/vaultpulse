import React from "react";

interface DigestPreviewProps {
  content: string;
  memoCount?: number;
  posted?: boolean;
}

export function DigestPreview({
  content,
  memoCount,
  posted,
}: DigestPreviewProps) {
  if (!content) {
    return (
      <p className="py-6 text-center text-sm text-[#6B7280]">
        No digest generated yet. Run a dry-run or live digest to preview it here.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {(memoCount !== undefined || posted !== undefined) && (
        <div className="flex items-center gap-3 text-xs text-[#6B7280]">
          {memoCount !== undefined && <span>Memos summarized: {memoCount}</span>}
          {posted !== undefined && (
            <span className="rounded-full border border-[#D9A44E]/50 bg-[#D9A44E]/15 px-2.5 py-0.5 text-[#1D2129]">
              {posted ? "Posted to Memos" : "Dry Run"}
            </span>
          )}
        </div>
      )}
      <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-xl border border-slate-200/80 bg-white/75 p-4 font-mono text-xs leading-relaxed text-[#1D2129]">
        {content}
      </pre>
    </div>
  );
}
