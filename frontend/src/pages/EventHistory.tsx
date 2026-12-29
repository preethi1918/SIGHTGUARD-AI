import { useCallback, useEffect, useState } from "react";
import { Bell, CheckCircle2, Save } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { AlertNotificationItem, NotificationSetting } from "../types";

export function EventHistory() {
  const [notifications, setNotifications] = useState<AlertNotificationItem[]>([]);
  const [settings, setSettings] = useState<NotificationSetting | null>(null);
  const [mutedDraft, setMutedDraft] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, cfg] = await Promise.all([
        api.getNotifications({
          severity: severityFilter || undefined,
          status: statusFilter || undefined,
          limit: 100,
        }),
        api.getNotificationSettings(),
      ]);
      setNotifications(list);
      setSettings(cfg);
      setMutedDraft((cfg.muted_cameras_json ?? []).join(", "));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load notifications.");
    } finally {
      setLoading(false);
    }
  }, [severityFilter, statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const saveSettings = async () => {
    if (!settings) return;
    setSaving(true);
    setError(null);
    try {
      const mutedList = mutedDraft
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api.updateNotificationSettings({
        ...settings,
        muted_cameras_json: mutedList,
      });
      setSettings(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update notification settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleAck = async (id: number) => {
    try {
      const updated = await api.acknowledgeNotification(id);
      setNotifications((prev) => prev.map((n) => (n.id === id ? updated : n)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to acknowledge notification.");
    }
  };

  const handleResolve = async (id: number) => {
    try {
      const updated = await api.resolveNotification(id);
      setNotifications((prev) => prev.map((n) => (n.id === id ? updated : n)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve notification.");
    }
  };

  if (loading && !settings) {
    return <LoadingState label="Loading alert notification history and routing settings..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Event & Notification History"
        subtitle="Manage alert routing, sound and browser push preferences, camera muting, and notification resolution."
        actions={
          <button
            type="button"
            onClick={() => void saveSettings()}
            disabled={saving || !settings}
            className="btn-primary"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save Alert Settings"}
          </button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadAll} />}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Settings Panel */}
        <div className="glass-panel space-y-4 p-5 lg:col-span-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Bell className="h-4 w-4 text-blue-400" />
            <span>Alert Preferences & Routing</span>
          </div>

          {settings && (
            <div className="space-y-3 text-xs">
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Enable Alert Routing</span>
                <input
                  type="checkbox"
                  checked={settings.enabled}
                  onChange={(e) => setSettings({ ...settings, enabled: e.target.checked })}
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Alert Sound Chime</span>
                <input
                  type="checkbox"
                  checked={settings.sound_enabled}
                  onChange={(e) => setSettings({ ...settings, sound_enabled: e.target.checked })}
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Browser Notifications</span>
                <input
                  type="checkbox"
                  checked={settings.browser_notifications_enabled}
                  onChange={(e) =>
                    setSettings({ ...settings, browser_notifications_enabled: e.target.checked })
                  }
                />
              </label>

              <div>
                <label className="block text-slate-400">Minimum Severity</label>
                <select
                  value={settings.min_severity}
                  onChange={(e) => setSettings({ ...settings, min_severity: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                >
                  <option value="LOW">LOW</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="HIGH">HIGH</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-400">Notification Cooldown (seconds)</label>
                <input
                  type="number"
                  min={0}
                  max={3600}
                  value={settings.cooldown_seconds}
                  onChange={(e) =>
                    setSettings({ ...settings, cooldown_seconds: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>

              <div>
                <label className="block text-slate-400">Muted Camera IDs (comma-separated)</label>
                <input
                  type="text"
                  placeholder="e.g. opencv_webcam:1"
                  value={mutedDraft}
                  onChange={(e) => setMutedDraft(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
            </div>
          )}
        </div>

        {/* History List */}
        <div className="glass-panel space-y-4 p-5 lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">
              Notification Log ({notifications.length})
            </h2>
            <div className="flex items-center gap-2 text-xs">
              <select
                aria-label="Filter notifications by severity"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-200"
              >
                <option value="">All Severities</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
              <select
                aria-label="Filter notifications by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-200"
              >
                <option value="">All Statuses</option>
                <option value="unread">Unread</option>
                <option value="read">Read</option>
                <option value="acknowledged">Acknowledged</option>
                <option value="resolved">Resolved</option>
              </select>
            </div>
          </div>

          {notifications.length === 0 ? (
            <EmptyState
              title="No Alert Notifications"
              description="Notifications appear here only when real verified behaviour events exceed configured thresholds and routing rules."
            />
          ) : (
            <div className="space-y-3">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className="rounded-xl border border-slate-800 bg-obsidian-950/70 p-4 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                          n.severity === "HIGH"
                            ? "bg-rose-500/20 text-rose-300"
                            : n.severity === "MEDIUM"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-sky-500/20 text-sky-300"
                        }`}
                      >
                        {n.severity}
                      </span>
                      <span className="font-semibold text-white">{n.title}</span>
                      <span className="font-mono text-[11px] text-slate-400">{n.camera_id}</span>
                    </div>
                    <span className="font-mono text-[11px] text-slate-400">
                      {(n.confidence * 100).toFixed(0)}% · {n.status}
                    </span>
                  </div>
                  <p className="mt-2 text-slate-300">{n.message}</p>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span>
                      Channels: {n.channels_json.join(", ")} ·{" "}
                      {new Date(n.created_at).toLocaleString()}
                    </span>
                    <div className="flex items-center gap-2">
                      {(n.status === "unread" || n.status === "read") && (
                        <button
                          type="button"
                          onClick={() => void handleAck(n.id)}
                          className="btn-secondary px-2.5 py-1 text-[11px]"
                        >
                          Acknowledge
                        </button>
                      )}
                      {n.status !== "resolved" && (
                        <button
                          type="button"
                          onClick={() => void handleResolve(n.id)}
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
