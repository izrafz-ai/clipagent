"use client";

import React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg text-sm font-semibold transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#f5c518]/60 disabled:pointer-events-none disabled:opacity-45 cursor-pointer whitespace-nowrap",
  {
    variants: {
      variant: {
        default: "bg-[#f5c518] text-[#0b0e14] hover:bg-[#ffd43b] shadow-sm",
        secondary: "bg-[#1a2030] text-zinc-100 border border-white/10 hover:bg-[#232b3f]",
        ghost: "text-zinc-300 hover:bg-white/8 hover:text-white",
        outline: "border border-white/15 bg-transparent text-zinc-200 hover:bg-white/6",
        danger: "bg-rose-500/15 text-rose-300 border border-rose-500/30 hover:bg-rose-500/25",
      },
      size: {
        sm: "h-8 px-3 text-xs",
        md: "h-10 px-4 text-sm",
        lg: "h-12 px-6 text-sm",
        icon: "h-9 w-9 p-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/8 bg-[#11151d] shadow-[0_8px_30px_rgba(0,0,0,0.28)]",
        className
      )}
      {...props}
    />
  );
}

export function Badge({
  className,
  variant = "default",
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & {
  variant?: "default" | "accent" | "success" | "warn" | "danger" | "info";
}) {
  const styles: Record<string, string> = {
    default: "bg-white/8 text-zinc-300 border-white/10",
    accent: "bg-[#f5c518]/15 text-[#ffd84d] border-[#f5c518]/30",
    success: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    warn: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    danger: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    info: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide",
        styles[variant],
        className
      )}
      {...props}
    />
  );
}

export function Progress({ value, className }: { value: number; className?: string }) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={cn("h-2.5 w-full overflow-hidden rounded-full bg-white/10", className)}>
      <div
        className="h-full rounded-full bg-gradient-to-r from-[#f5c518] via-[#fbbf24] to-[#38bdf8] transition-all duration-300"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export function Input({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-10 w-full rounded-lg border border-white/12 bg-[#0c0f16] px-3 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-[#f5c518]/60 focus:outline-none focus:ring-2 focus:ring-[#f5c518]/20",
        className
      )}
      {...props}
    />
  );
}

export function Select({ className, children, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-10 w-full rounded-lg border border-white/12 bg-[#0c0f16] px-3 text-sm text-zinc-100 focus:border-[#f5c518]/60 focus:outline-none focus:ring-2 focus:ring-[#f5c518]/20 cursor-pointer",
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function Toast({ message, onClose }: { message: string | null; onClose: () => void }) {
  if (!message) return null;
  return (
    <div className="fixed bottom-5 right-5 z-50 flex items-center gap-3 rounded-xl border border-white/15 bg-[#181d29] px-4 py-3 text-sm font-medium text-white shadow-2xl">
      <span>{message}</span>
      <button onClick={onClose} className="text-xs text-zinc-400 hover:text-white cursor-pointer">
        Dismiss
      </button>
    </div>
  );
}
