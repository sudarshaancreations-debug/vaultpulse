import React from "react";

interface GlassCardProps {
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

export function GlassCard({
  title,
  subtitle,
  action,
  children,
  className = "",
}: GlassCardProps) {
  return (
    <section
      className={`liquid-glass rounded-2xl p-6 transition-all duration-200 ${className}`}
    >
      {(title || subtitle || action) && (
        <header className="mb-5 flex items-start justify-between gap-4 border-b border-slate-200/70 pb-4">
          <div>
            {title && (
              <h2 className="text-base font-semibold tracking-tight text-[#1D2129]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-0.5 text-xs text-[#6B7280]">{subtitle}</p>
            )}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </header>
      )}
      {children}
    </section>
  );
}
