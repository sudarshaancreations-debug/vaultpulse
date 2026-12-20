"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  FileText,
  FolderSync,
  RefreshCw,
  Settings,
  Sparkles,
  Webhook,
} from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import "./globals.css";

const navItems = [
  { href: "/", label: "Overview", icon: Activity },
  { href: "/sync", label: "Vault Sync", icon: FolderSync },
  { href: "/digests", label: "Digests", icon: FileText },
  { href: "/rules", label: "Rules & Webhooks", icon: Webhook },
];

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const pathname = usePathname();
  const [syncing, setSyncing] = useState(false);

  const currentLabel =
    navItems.find((item) => item.href === pathname)?.label ?? "Overview";

  const handleGlobalSync = async () => {
    setSyncing(true);
    try {
      await api.runSync();
      window.dispatchEvent(new CustomEvent("memos-pulse:refresh"));
    } finally {
      setSyncing(false);
    }
  };

  return (
    <html lang="en">
      <head>
        <title>VaultPulse</title>
      </head>
      <body className="antialiased">
        <div className="mx-auto flex min-h-screen max-w-7xl flex-col gap-6 px-4 py-6 lg:flex-row lg:px-8">
          <aside className="liquid-glass flex w-full shrink-0 flex-col justify-between rounded-3xl p-5 lg:w-64">
            <div>
              <div className="mb-8 flex items-center gap-3 px-2">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white/90 text-[#1D2129] shadow-sm">
                  <Sparkles className="h-4 w-4 text-[#D9A44E]" />
                </div>
                <div>
                  <h1 className="text-sm font-semibold tracking-tight text-[#1D2129]">
                    VaultPulse
                  </h1>
                  <p className="font-mono text-[11px] text-[#6B7280]">
                    v1.0.0 • 127.0.0.1
                  </p>
                </div>
              </div>

              <nav className="space-y-1.5">
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      className={`flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                        active
                          ? "border border-[#D9A44E]/45 bg-[#D9A44E]/15 text-[#1D2129] shadow-sm"
                          : "text-[#6B7280] hover:bg-white/70 hover:text-[#1D2129]"
                      }`}
                    >
                      <span className="flex items-center gap-3">
                        <Icon
                          className={`h-4 w-4 ${
                            active ? "text-[#D9A44E]" : "text-[#6B7280]"
                          }`}
                        />
                        <span>{item.label}</span>
                      </span>
                      {active && (
                        <span className="h-2 w-2 rounded-full bg-[#D9A44E]" />
                      )}
                    </Link>
                  );
                })}
              </nav>
            </div>

            <div className="mt-8 space-y-3">
              <div className="rounded-xl border border-slate-200/80 bg-white/60 p-3 text-[11px] text-[#6B7280]">
                <p className="font-medium text-[#1D2129]">v1.0.0 • MIT License</p>
                <p className="mt-0.5">Memos 26.10+ /api/ Ready</p>
              </div>
              <Link
                href="/rules"
                className="flex items-center gap-2.5 px-2 py-1 text-xs font-medium text-[#6B7280] hover:text-[#1D2129]"
              >
                <Settings className="h-3.5 w-3.5" />
                <span>Settings</span>
              </Link>
            </div>
          </aside>

          <div className="flex flex-1 flex-col gap-5">
            <header className="flex flex-wrap items-center justify-between gap-4 px-1">
              <div className="space-y-1">
                <p className="text-xs font-medium text-[#6B7280]">
                  VaultPulse <span className="mx-1.5">/</span>
                  <span className="text-[#1D2129]">{currentLabel}</span>
                </p>
                <div className="inline-flex items-center gap-2 rounded-full border border-slate-200/90 bg-white/75 px-3 py-1 text-[11px] font-medium text-[#1D2129] shadow-sm">
                  <span className="h-2 w-2 rounded-full bg-[#D9A44E]" />
                  <span>Memos Connected: 127.0.0.1:8788</span>
                </div>
              </div>

              <button
                onClick={handleGlobalSync}
                disabled={syncing}
                className="inline-flex items-center gap-2 rounded-xl border border-[#D9A44E] bg-[#D9A44E] px-4 py-2 text-xs font-semibold text-[#1D2129] shadow-sm transition hover:bg-[#D9A44E]/90 disabled:opacity-60"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`}
                />
                <span>{syncing ? "Syncing..." : "Sync Now"}</span>
              </button>
            </header>

            <main className="flex-1 space-y-6">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
