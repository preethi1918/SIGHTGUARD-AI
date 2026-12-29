import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, FileDown, HardHat, Save, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { BehaviourConfig, BehaviourIncident } from "../types";

export function WorkplaceSafety() {
  const [config, setConfig] = useState<BehaviourConfig | null>(null);
  const [incidents, setIncidents] = useState<BehaviourIncident[]>([]);
  const [polygonText, setPolygonText] = useState("[[0.62,0.15],[0.96,0.15],[0.96,0.92],[0.62,0.92]]");
  const [riskFilter, setRiskFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cfg, incList] = await Promise.all([
        api.getBehaviourConfig(),
        api.getBehaviourIncidents({
          risk_level: riskFilter || undefined,
          status: statusFilter || undefined,
        }),
      ]);
      setConfig(cfg);
      setPolygonText(JSON.stringify(cfg.restricted_zone_polygon));
      setIncidents(incList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load behaviour & safety data.");
    } finally {
      setLoading(false);
    }
  }, [riskFilter, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveConfig = async () => {
    if (!config) return;
    setSaving(true);
    setError(null);
    try {
      const parsedPoly = JSON.parse(polygonText) as number[][];
      const updated = await api.updateBehaviourConfig({
        ...config,
        restricted_zone_polygon: parsedPoly,
      });
      setConfig(updated);
      setPolygonText(JSON.stringify(updated.restricted_zone_polygon));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Invalid polygon coordinates or configuration."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleAcknowledge = async (id: number) => {
    try {
      const updated = await api.acknowledgeBehaviourIncident(id);
      setIncidents((prev) => prev.map((item) => (item.id === id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to acknowledge incident.");
    }
  };

  const handleResolve = async (id: number) => {
    try {
      const updated = await api.resolveBehaviourIncident(id);
      setIncidents((prev) => prev.map((item) => (item.id === id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve incident.");
    }
  };

  if (loading && !config) {
    return <LoadingState label="Loading behaviour rules & incident ledger..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Workplace Safety & Behaviour Engine"
        subtitle="Configure temporal fall-candidate checks, loitering dwell thresholds, restricted polygon zones, and review generated incidents."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <a href={api.getIncidentsCsvUrl()} className="btn-secondary">
              <FileDown className="h-4 w-4" />
              Export CSV
            </a>
            <button
              type="button"
              onClick={() => void handleSaveConfig()}
              disabled={saving || !config}
              className="btn-primary"
            >
              <Save className="h-4 w-4" />
              {saving ? "Saving Rules..." : "Save Behaviour Rules"}
            </button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadData} />}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Rule Configuration */}
        <div className="glass-panel space-y-4 p-5 lg:col-span-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <HardHat className="h-4 w-4 text-blue-400" />
            <span>Temporal Behaviour Configuration</span>
          </div>

          {config && (
            <div className="space-y-3 text-xs">
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Fall-Like Candidate Detection</span>
                <input
                  type="checkbox"
                  checked={config.fall_detection_enabled}
                  onChange={(e) =>
                    setConfig({ ...config, fall_detection_enabled: e.target.checked })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Loitering Detection</span>
                <input
                  type="checkbox"
                  checked={config.loitering_detection_enabled}
                  onChange={(e) =>
                    setConfig({ ...config, loitering_detection_enabled: e.target.checked })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Restricted Polygon Monitoring</span>
                <input
                  type="checkbox"
                  checked={config.restricted_zone_enabled}
                  onChange={(e) =>
                    setConfig({ ...config, restricted_zone_enabled: e.target.checked })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Unusual Temporal Movement</span>
                <input
                  type="checkbox"
                  checked={config.unusual_movement_enabled}
                  onChange={(e) =>
                    setConfig({ ...config, unusual_movement_enabled: e.target.checked })
                  }
                />
              </label>

              <div className="grid grid-cols-2 gap-3 pt-1">
                <div>
                  <label className="block text-slate-400">Loitering Duration (s)</label>
                  <input
                    type="number"
                    min={1}
                    max={3600}
                    step={0.5}
                    value={config.loitering_duration_seconds}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        loitering_duration_seconds: Number(e.target.value),
                      })
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400">Min Consecutive Frames</label>
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={config.min_consecutive_frames}
                    onChange={(e) =>
                      setConfig({ ...config, min_consecutive_frames: Number(e.target.value) })
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400">Event Confidence Min</label>
                  <input
                    type="number"
                    min={0.1}
                    max={0.99}
                    step={0.05}
                    value={config.event_confidence_threshold}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        event_confidence_threshold: Number(e.target.value),
                      })
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400">Alert Cooldown (s)</label>
                  <input
                    type="number"
                    min={0.5}
                    max={600}
                    step={0.5}
                    value={config.cooldown_seconds}
                    onChange={(e) =>
                      setConfig({ ...config, cooldown_seconds: Number(e.target.value) })
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-400">
                  Restricted Zone Polygon (Normalized [x, y] pairs)
                </label>
                <textarea
                  rows={2}
                  value={polygonText}
                  onChange={(e) => setPolygonText(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 p-2 font-mono text-[11px] text-sky-200"
                />
              </div>
            </div>
          )}
        </div>

        {/* Incident Queue */}
        <div className="glass-panel space-y-4 p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <ShieldAlert className="h-4 w-4 text-amber-400" />
              <span>Generated Behaviour Incidents ({incidents.length})</span>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <select
                aria-label="Filter by risk level"
                value={riskFilter}
                onChange={(e) => setRiskFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-200"
              >
                <option value="">All Risks</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
              <select
                aria-label="Filter by incident status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-200"
              >
                <option value="">All Statuses</option>
                <option value="open">Open</option>
                <option value="acknowledged">Acknowledged</option>
                <option value="resolved">Resolved</option>
              </select>
            </div>
          </div>

          {incidents.length === 0 ? (
            <EmptyState
              title="No Behaviour Incidents Recorded"
              description="Multi-frame verified incidents will appear here once active monitoring detects a zone breach, loitering, unusual motion, or fall-like candidate."
            />
          ) : (
            <div className="space-y-3">
              {incidents.map((inc) => (
                <div
                  key={inc.id}
                  className="rounded-xl border border-slate-800 bg-obsidian-950/70 p-4 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                          inc.risk_level === "HIGH"
                            ? "bg-rose-500/20 text-rose-300"
                            : inc.risk_level === "MEDIUM"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-sky-500/20 text-sky-300"
                        }`}
                      >
                        {inc.risk_level}
                      </span>
                      <span className="font-semibold text-white">
                        {inc.incident_type.replace(/_/g, " ")}
                      </span>
                      {inc.is_candidate && (
                        <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-200">
                          <AlertTriangle className="h-3 w-3" />
                          Candidate · Verify
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[11px] text-slate-400">
                      {inc.camera_id} · {(inc.confidence * 100).toFixed(0)}% conf · {inc.status}
                    </span>
                  </div>
                  <p className="mt-2 text-slate-300">{inc.summary}</p>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span>
                      Track #{inc.track_id ?? "—"} · {inc.consecutive_frames} frames ·{" "}
                      {new Date(inc.created_at).toLocaleString()}
                    </span>
                    <div className="flex items-center gap-2">
                      <Link
                        to={`/incidents/${inc.id}`}
                        className="btn-secondary px-2.5 py-1 text-[11px]"
                      >
                        Details / PDF
                      </Link>
                      {inc.status === "open" && (
                        <button
                          type="button"
                          onClick={() => void handleAcknowledge(inc.id)}
                          className="btn-secondary px-2.5 py-1 text-[11px]"
                        >
                          Acknowledge
                        </button>
                      )}
                      {inc.status !== "resolved" && (
                        <button
                          type="button"
                          onClick={() => void handleResolve(inc.id)}
                          className="btn-primary px-2.5 py-1 text-[11px]"
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          Resolve
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
