"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FolderKanban,
  Home,
  Library,
  Menu,
  Scissors,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/", label: "Home", icon: Home },
  { href: "/?mode=agent", label: "Creator Agent", icon: Sparkles, match: "/agent" },
  { href: "/projects", label: "My Projects", icon: FolderKanban },
  { href: "/library", label: "Library", icon: Library },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  const isActive = (href: string, label: string) => {
    if (label === "Home") return pathname === "/";
    if (label === "Creator Agent") return pathname.startsWith("/projects/") || pathname.startsWith("/editor/");
    if (label === "My Projects") return pathname === "/projects";
    return pathname === href || pathname.startsWith(href + "/");
  };

  const navContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div>
        <Link href="/" className="mb-8 flex items-center gap-2.5 px-2" onClick={() => setOpen(false)}>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#f5c518] to-[#f97316] text-[#090b10] shadow-lg shadow-[#f5c518]/20">
            <Scissors className="h-5 w-5" strokeWidth={2.5} />
          </div>
          <div>
            <div className="text-base font-extrabold tracking-tight text-white">ClipAgent</div>
            <div className="text-[10px] font-medium uppercase tracking-widest text-zinc-500">
              AI Clip Studio
            </div>
          </div>
        </Link>

        <nav className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = isActive(item.href, item.label);
            return (
              <Link
                key={item.label}
                href={item.href}
                onClick={() => setOpen(false)}
                className={cn(
                  "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-[#f5c518]/12 text-[#ffd84d] border border-[#f5c518]/25"
                    : "text-zinc-400 hover:bg-white/5 hover:text-zinc-100 border border-transparent"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="rounded-xl border border-white/8 bg-[#141923] p-3 text-xs text-zinc-400">
        <div className="mb-1 font-semibold text-zinc-200">Local-First Studio</div>
        <p className="leading-relaxed text-zinc-500">
          Runs Whisper, OpenCV face crop &amp; FFmpeg locally. Media stays inside <code>/storage</code>.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Mobile top bar */}
      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-white/8 bg-[#0b0e14]/95 px-4 py-3 backdrop-blur lg:hidden">
        <Link href="/" className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#f5c518] text-[#0b0e14]">
            <Scissors className="h-4 w-4" strokeWidth={2.5} />
          </div>
          <span className="font-bold text-white">ClipAgent</span>
        </Link>
        <button
          onClick={() => setOpen(!open)}
          className="rounded-lg border border-white/10 p-2 text-zinc-300 cursor-pointer"
          aria-label="Toggle menu"
        >
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="w-64 border-r border-white/8 bg-[#0d1017]">{navContent}</div>
          <div className="flex-1 bg-black/60" onClick={() => setOpen(false)} />
        </div>
      )}

      {/* Desktop fixed sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-60 lg:flex-col border-r border-white/8 bg-[#0b0e14]">
        {navContent}
      </aside>
    </>
  );
}
