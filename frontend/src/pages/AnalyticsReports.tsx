import { useCallback, useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, Clock, FileDown, ShieldAlert } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { AnalyticsOverview } from "../types";

const RISK_COLORS: Record<string, string> = {
  HIGH: "#f43f5e",
  MEDIUM: "#f59e0b",
  LOW: "#38bdf8",
};

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(0)}s`;
  const mins = Math.floor(seconds / 60);
  const rem = Math.round(seconds % 60);
  if (mins < 60) return `${mins}m ${rem}s`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ${mins % 60}m`;
}

export function AnalyticsReports() {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const overview = await api.getAnalyticsOverview(
        startDate || undefined,
        endDate || undefined
      );
      setData(overview);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load safety analytics.");
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  if (loading && !data) {
    return <LoadingState label="Computing database-backed safety analytics..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Safety Analytics & Reports"
        subtitle="Real-time metrics aggregated strictly from stored incidents, monitoring sessions, and measured CV telemetry."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={api.getAnalyticsCsvUrl(startDate || undefined, endDate || undefined)}
              className="btn-secondary"
            >
              <FileDown className="h-4 w-4" />
              Export CSV
            </a>
            <a
              href={api.getAnalyticsJsonUrl(startDate || undefined, endDate || undefined)}
              className="btn-primary"
            >
              <FileDown className="h-4 w-4" />
              Download JSON Report
            </a>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadAnalytics} />}

      {/* Date Range Filters */}
      <div className="glass-panel flex flex-wrap items-end gap-4 p-4 text-xs">
        <div>
          <label htmlFor="analytics-start-date" className="block text-slate-400">
            Start Date
          </label>
          <input
            id="analytics-start-date"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1 rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-1.5 text-slate-100"
          />
        </div>
        <div>
          <label htmlFor="analytics-end-date" className="block text-slate-400">
            End Date
          </label>
          <input
            id="analytics-end-date"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1 rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-1.5 text-slate-100"
          />
        </div>
        {(startDate || endDate) && (
          <button
            type="button"
            onClick={() => {
              setStartDate("");
              setEndDate("");
            }}
            className="btn-secondary text-xs"
          >
            Clear Filter
          </button>
        )}
      </div>

      {data && (
        <>
          {/* KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
            <div className="metric-card">
              <div className="text-xs text-slate-400">Total Incidents</div>
              <div className="mt-1 text-2xl font-bold text-white" data-testid="kpi-total">
                {data.total_incidents}
              </div>
            </div>
            <div className="metric-card">
              <div className="text-xs text-slate-400">Resolved Incidents</div>
              <div className="mt-1 text-2xl font-bold text-emerald-400" data-testid="kpi-resolved">
                {data.resolved_incidents}
              </div>
            </div>
            <div className="metric-card">
              <div className="text-xs text-slate-400">Pending Incidents</div>
              <div className="mt-1 text-2xl font-bold text-amber-300" data-testid="kpi-pending">
                {data.pending_incidents}
              </div>
            </div>
            <div className="metric-card">
              <div className="flex items-center gap-1 text-xs text-slate-400">
                <Clock className="h-3.5 w-3.5" />
                Monitoring Uptime
              </div>
              <div className="mt-1 text-xl font-bold text-blue-300">
                {formatDuration(data.monitoring_uptime_seconds)}
              </div>
            </div>
            <div className="metric-card">
              <div className="flex items-center gap-1 text-xs text-slate-400">
                <Activity className="h-3.5 w-3.5" />
                Avg Inference Latency
              </div>
              <div className="mt-1 font-mono text-xl font-bold text-sky-300">
                {data.performance_metrics.avg_inference_ms.toFixed(1)} ms
              </div>
            </div>
            <div className="metric-card">
              <div className="flex items-center gap-1 text-xs text-slate-400">
                <ShieldAlert className="h-3.5 w-3.5" />
                Avg Confidence
              </div>
              <div className="mt-1 font-mono text-xl font-bold text-white">
                {(data.performance_metrics.avg_detection_confidence * 100).toFixed(1)}%
              </div>
            </div>
          </div>

          {data.total_incidents === 0 && data.total_sessions === 0 ? (
            <EmptyState
              title="No Recorded Monitoring Data Yet"
              description="Metrics remain at zero until real monitoring sessions and verified safety events are persisted in SQLite."
            />
          ) : (
            <div className="grid gap-6 lg:grid-cols-12">
              {/* Trends by Date */}
              <div className="glass-panel p-5 lg:col-span-8">
                <h2 className="mb-4 text-sm font-semibold text-white">Incident Trends by Date</h2>
                {data.trends_by_date.length === 0 ? (
                  <p className="py-12 text-center text-xs text-slate-400">
                    No incidents recorded in selected date window.
                  </p>
                ) : (
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={200}>
                      <AreaChart data={data.trends_by_date}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                        <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0a1122",
                            borderColor: "#1e293b",
                            color: "#f8fafc",
                          }}
                        />
                        <Area
                          type="monotone"
                          dataKey="total"
                          stroke="#3b82f6"
                          fill="#3b82f6"
                          fillOpacity={0.2}
                          name="Total Incidents"
                        />
                        <Area
                          type="monotone"
                          dataKey="resolved"
                          stroke="#10b981"
                          fill="#10b981"
                          fillOpacity={0.15}
                          name="Resolved"
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              {/* Risk Distribution */}
              <div className="glass-panel p-5 lg:col-span-4">
                <h2 className="mb-4 text-sm font-semibold text-white">Risk Distribution</h2>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={200} minHeight={200}>
                    <PieChart>
                      <Pie
                        data={data.risk_distribution}
                        dataKey="count"
                        nameKey="risk_level"
                        cx="50%"
                        cy="50%"
                        innerRadius={45}
                        outerRadius={75}
                        paddingAngle={3}
                      >
                        {data.risk_distribution.map((entry) => (
                          <Cell
                            key={entry.risk_level}
                            fill={RISK_COLORS[entry.risk_level] ?? "#64748b"}
                          />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0a1122",
                          borderColor: "#1e293b",
                          color: "#f8fafc",
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Camera-Wise Analytics */}
              <div className="glass-panel p-5 lg:col-span-6">
                <h2 className="mb-4 text-sm font-semibold text-white">Camera-Wise Analytics</h2>
                {data.camera_analytics.length === 0 ? (
                  <p className="py-10 text-center text-xs text-slate-400">No camera activity yet.</p>
                ) : (
                  <div className="h-60 w-full">
                    <ResponsiveContainer width="100%" height="100%" minWidth={220} minHeight={180}>
                      <BarChart data={data.camera_analytics}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="camera_id" stroke="#94a3b8" fontSize={11} />
                        <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0a1122",
                            borderColor: "#1e293b",
                            color: "#f8fafc",
                          }}
                        />
                        <Bar dataKey="incidents" fill="#3b82f6" name="Incidents" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="open_incidents" fill="#f59e0b" name="Open" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              {/* Event Type Distribution */}
              <div className="glass-panel p-5 lg:col-span-6">
                <h2 className="mb-4 text-sm font-semibold text-white">Event-Type Distribution</h2>
                {data.event_type_distribution.length === 0 ? (
                  <p className="py-10 text-center text-xs text-slate-400">No events recorded yet.</p>
                ) : (
                  <div className="h-60 w-full">
                    <ResponsiveContainer width="100%" height="100%" minWidth={220} minHeight={180}>
                      <BarChart data={data.event_type_distribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="event_type" stroke="#94a3b8" fontSize={11} />
                        <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0a1122",
                            borderColor: "#1e293b",
                            color: "#f8fafc",
                          }}
                        />
                        <Bar dataKey="count" fill="#0ea5e9" name="Count" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
