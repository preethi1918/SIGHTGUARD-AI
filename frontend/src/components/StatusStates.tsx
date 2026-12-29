import React from "react";
import { AlertTriangle, Inbox, Loader2 } from "lucide-react";

export function SectionHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function LoadingState({ label = "Loading data..." }: { label?: string }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label={label}
      className="glass-panel flex items-center justify-center gap-3 p-10 text-slate-300"
    >
      <Loader2 className="h-5 w-5 animate-spin text-blue-400" />
      <span className="text-sm">{label}</span>
    </div>
  );
}

export function DashboardSkeleton({ cards = 4 }: { cards?: number }) {
  return (
    <div role="status" aria-busy="true" aria-label="Loading view skeleton" className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: cards }, (_, idx) => (
          <div key={idx} className="metric-card space-y-2.5 animate-pulse">
            <div className="h-3 w-24 rounded bg-slate-800/80" />
            <div className="h-6 w-32 rounded bg-slate-800" />
          </div>
        ))}
      </div>
      <div className="glass-panel h-48 animate-pulse p-5" />
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="glass-panel flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 rounded-full border border-slate-700 bg-obsidian-850 p-3 text-blue-400">
        <Inbox className="h-6 w-6" />
      </div>
      <h3 className="text-base font-medium text-white">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-400">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200"
    >
      <div className="flex items-center gap-2">
        <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button onClick={onRetry} className="btn-secondary px-3 py-1 text-xs">
          Retry
        </button>
      )}
    </div>
  );
}
