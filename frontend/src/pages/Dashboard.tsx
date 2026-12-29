import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  Camera,
  CheckCircle2,
  Eye,
  LayoutGrid,
  ShieldCheck,
} from "lucide-react";
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DashboardSkeleton, EmptyState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type {
  AlertNotificationItem,
  AnalyticsOverview,
  CameraFleetHealth,
  HealthStatus,
  SystemCapabilities,
} from "../types";

export function Dashboard({
  health,
  capabilities,
}: {
  health: HealthStatus | null;
  capabilities: SystemCapabilities | null;
}) {
  const [analytics, setAnalytics] = useState<AnalyticsOverview | null>(null);
  const [fleet, setFleet] = useState<CameraFleetHealth | null>(null);
  const [alerts, setAlerts] = useState<AlertNotificationItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getAnalyticsOverview().catch(() => null),
      api.getCameraFleetHealth().catch(() => null),
      api.getNotifications({ limit: 5 }).catch(() => []),
    ])
      .then(([a, f, n]) => {
        if (!active) return;
        if (a && typeof a.total_incidents === "number") setAnalytics(a);
        if (f && Array.isArray(f.cameras)) setFleet(f);
        if (Array.isArray(n)) setAlerts(n);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const hasChartData = Boolean(analytics && analytics.total_incidents > 0);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="SIGHTGUARD AI Overview"
        subtitle="One Camera. Multiple Intelligence Systems. Privacy-first local computer vision command center."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link to="/live" className="btn-primary">
              <Camera className="h-4 w-4" />
              Live Camera
            </Link>
            <Link to="/cameras" className="btn-secondary">
              <LayoutGrid className="h-4 w-4" />
              Camera Grid
            </Link>
          </div>
        }
      />

      {loading && !health ? (
        <DashboardSkeleton cards={4} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="metric-card">
              <div className="text-xs text-slate-400">Backend Status</div>
              <div className="mt-1 text-lg font-semibold text-white">
                {health?.status?.toUpperCase() ?? "CHECKING"}
              </div>
              <div className="mt-1 text-[11px] text-emerald-400">
                {health?.database_connected ? "SQLite Connected" : "Offline"}
              </div>
            </div>

            <div className="metric-card">
              <div className="text-xs text-slate-400">Active Profile</div>
              <div className="mt-1 truncate text-lg font-semibold text-blue-300">
                {health?.active_profile_slug ?? "—"}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                {capabilities?.available_profiles.length ?? 0} Registered Profiles
              </div>
            </div>

            <div className="metric-card">
              <div className="text-xs text-slate-400">Camera Fleet</div>
              <div className="mt-1 flex items-center gap-2 text-lg font-semibold text-white">
                <span>
                  {fleet ? `${fleet.active_cameras} / ${fleet.total_cameras}` : "0 / 0"}
                </span>
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                Active / Registered Streams
              </div>
            </div>

            <div className="metric-card">
              <div className="text-xs text-slate-400">Recorded Incidents</div>
              <div className="mt-1 text-lg font-semibold text-white">
                {analytics ? analytics.total_incidents : 0}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                {analytics
                  ? `${analytics.pending_incidents} pending · ${analytics.resolved_incidents} resolved`
                  : "No incidents persisted"}
              </div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-12">
            {/* Genuine Analytics Chart or Honest Empty State */}
            <div className="glass-panel p-5 lg:col-span-7">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Activity className="h-4 w-4 text-blue-400" />
                  Incident Risk Distribution
                </h2>
                <Link to="/analytics" className="text-xs font-medium text-blue-400 hover:underline">
                  Full Analytics
                </Link>
              </div>
              {hasChartData && analytics ? (
                <div className="mt-4 h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={analytics.risk_distribution}>
                      <XAxis dataKey="risk_level" stroke="#94a3b8" fontSize={12} />
                      <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="mt-4">
                  <EmptyState
                    title="No Verified Incidents Yet"
                    description="Start a live camera or multi-camera stream to record real temporal behaviour telemetry without synthetic metrics."
                  />
                </div>
              )}
            </div>

            {/* Recent Alerts & Responsible AI Commitments */}
            <div className="glass-panel space-y-4 p-5 lg:col-span-5">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                  <AlertTriangle className="h-4 w-4 text-amber-400" />
                  Recent Safety Alerts
                </h2>
                <Link to="/events" className="text-xs font-medium text-blue-400 hover:underline">
                  View History
                </Link>
              </div>
              {alerts.length === 0 ? (
                <p className="text-xs text-slate-400">
                  Zero unread or historical alerts logged in database.
                </p>
              ) : (
                <ul className="space-y-2.5 text-xs">
                  {alerts.map((alert) => (
                    <li
                      key={alert.id}
                      className="rounded-lg border border-slate-800 bg-obsidian-950/60 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">{alert.title}</span>
                        <span className="rounded bg-blue-600/20 px-1.5 py-0.5 font-mono text-[10px] text-blue-300">
                          {alert.severity}
                        </span>
                      </div>
                      <div className="mt-1 text-slate-400">
                        {alert.camera_id} · {new Date(alert.created_at).toLocaleString()}
                      </div>
                    </li>
                  ))}
                </ul>
              )}

              <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-3 text-xs text-slate-300">
                <div className="flex items-center gap-2 font-semibold text-emerald-300">
                  <ShieldCheck className="h-4 w-4 shrink-0" />
                  Privacy-First Processing Active
                </div>
                <p className="mt-1 text-[11px] text-slate-400">
                  All video processing runs in memory; no continuous video storage or facial
                  recognition is active.
                </p>
              </div>
            </div>
          </div>

          <div className="glass-panel p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Eye className="h-4 w-4 text-blue-400" />
              Intelligence Profiles Ready
            </h2>
            {capabilities && capabilities.available_profiles.length > 0 ? (
              <div className="mt-3 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                {capabilities.available_profiles.map((p) => (
                  <div
                    key={p.slug}
                    className="rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-sm"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-white">{p.name}</span>
                      {p.is_active && (
                        <span className="inline-flex items-center gap-1 rounded bg-blue-600/30 px-2 py-0.5 text-[11px] text-blue-300">
                          <CheckCircle2 className="h-3 w-3" />
                          Active
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{p.tagline}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-xs text-slate-400">
                No intelligence profiles returned by backend yet.
              </p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
