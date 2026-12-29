import { useCallback, useEffect, useState } from "react";
import { Archive, Database, History, ShieldCheck, Trash2, Users } from "lucide-react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import type {
  AuditLogItem,
  AuthUser,
  ConsentRecordItem,
  DatabaseStats,
  DataRetentionPolicy,
  EvidencePolicy,
  UserRole,
} from "../types";

const ROLE_OPTIONS: { value: UserRole; label: string }[] = [
  { value: "administrator", label: "Administrator" },
  { value: "security_manager", label: "Security Manager" },
  { value: "monitoring_operator", label: "Monitoring Operator" },
  { value: "viewer", label: "Viewer" },
];

export function PrivacySettings() {
  const { user } = useAuth();
  const isAdmin = user?.role === "administrator";
  const canManageConfig = user?.role === "administrator" || user?.role === "security_manager";

  const [consents, setConsents] = useState<ConsentRecordItem[]>([]);
  const [policy, setPolicy] = useState<EvidencePolicy | null>(null);
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [auditCategory, setAuditCategory] = useState<string>("");
  const [retention, setRetention] = useState<DataRetentionPolicy | null>(null);
  const [dbStats, setDbStats] = useState<DatabaseStats | null>(null);
  const [ephemeralStorage, setEphemeralStorage] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [confirmPurgeOpen, setConfirmPurgeOpen] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [c, p, caps] = await Promise.all([
        api.getConsents(),
        api.getEvidencePolicy(),
        api.getCapabilities().catch(() => null),
      ]);
      setConsents(Array.isArray(c) ? c : []);
      if (p && typeof p.snapshot_capture_enabled === "boolean") setPolicy(p);
      setEphemeralStorage(Boolean(caps?.ephemeral_filesystem));

      if (canManageConfig) {
        const [logs, ret] = await Promise.all([
          api.getAuditLogs({ category: auditCategory || undefined, limit: 30 }),
          api.getDataRetentionPolicy(),
        ]);
        if (Array.isArray(logs)) setAuditLogs(logs);
        if (ret && typeof ret.audit_log_retention_days === "number") setRetention(ret);
      }

      if (isAdmin) {
        const [list, stats] = await Promise.all([api.listUsers(), api.getDatabaseStats()]);
        if (Array.isArray(list)) setUsers(list);
        if (stats && typeof stats.journal_mode === "string") setDbStats(stats);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load privacy and access settings");
    } finally {
      setLoading(false);
    }
  }, [isAdmin, canManageConfig, auditCategory]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleConsentToggle = async (purpose: string, nextGranted: boolean) => {
    setStatusMsg(null);
    try {
      const updated = await api.updateConsent(purpose, nextGranted);
      setConsents((prev) => prev.map((item) => (item.purpose === purpose ? updated : item)));
      setStatusMsg(`Consent updated for ${purpose}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update consent.");
    }
  };

  const handlePolicySave = async (patch: Partial<EvidencePolicy>) => {
    setStatusMsg(null);
    try {
      const updated = await api.updateEvidencePolicy(patch);
      setPolicy(updated);
      setStatusMsg("Evidence retention policy saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update evidence policy.");
    }
  };

  const handlePurgeExpired = async () => {
    setStatusMsg(null);
    try {
      const res = await api.purgeExpiredEvidence();
      setStatusMsg(`Purged ${res.purged} expired evidence file(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to purge expired evidence.");
    }
  };

  const handleRoleChange = async (userId: number, role: UserRole) => {
    setStatusMsg(null);
    try {
      const updated = await api.updateUserRole(userId, role);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setStatusMsg(`Updated role for ${updated.username} to ${updated.role}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user role.");
    }
  };

  const handleStatusToggle = async (userId: number, isActive: boolean) => {
    setStatusMsg(null);
    try {
      const updated = await api.updateUserStatus(userId, isActive);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setStatusMsg(`${updated.username} is now ${updated.is_active ? "active" : "disabled"}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update account status.");
    }
  };

  const handleRetentionSave = async (patch: Partial<DataRetentionPolicy>) => {
    setStatusMsg(null);
    try {
      const updated = await api.updateDataRetentionPolicy(patch);
      setRetention(updated);
      setStatusMsg("Database retention policy updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update retention policy.");
    }
  };

  const handleRunMaintenance = async () => {
    setStatusMsg(null);
    try {
      const res = await api.runDatabaseMaintenance();
      setStatusMsg(
        `Maintenance complete: archived ${res.archived_incidents} resolved incident(s), cleaned ${res.purged_revoked_tokens} expired token(s), pruned ${res.purged_audit_logs} old log(s).`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Database maintenance failed.");
    }
  };

  if (loading) {
    return <LoadingState label="Loading privacy and RBAC controls..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Privacy, Consent & Access Controls"
        subtitle="Explicit purpose consent, local-only frame processing, retention policies, and RBAC."
      />

      {error && <ErrorBanner message={error} onRetry={loadData} />}
      {statusMsg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {statusMsg}
        </div>
      )}

      {/* Consent Controls */}
      <div className="glass-panel p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          Purpose-Specific Consent Records
        </div>
        {!canManageConfig && (
          <p className="mt-1 text-xs text-amber-300">
            Read-only view: Security Manager or Administrator role required to modify consent or
            retention policy.
          </p>
        )}
        <div className="mt-4 space-y-3">
          {consents.map((item) => (
            <div
              key={item.id}
              className="flex flex-col justify-between gap-3 rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 sm:flex-row sm:items-center"
            >
              <div>
                <div className="text-sm font-medium text-white">{item.purpose}</div>
                <p className="text-xs text-slate-400">{item.scope_description}</p>
              </div>
              <button
                type="button"
                disabled={!canManageConfig}
                onClick={() => handleConsentToggle(item.purpose, !item.granted)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors disabled:opacity-50 ${
                  item.granted
                    ? "border border-emerald-500/40 bg-emerald-500/20 text-emerald-200"
                    : "border border-slate-700 bg-obsidian-900 text-slate-300"
                }`}
              >
                {item.granted ? "Consent Granted" : "Revoked / Off"}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Evidence Retention Policy */}
      {policy && (
        <div className="glass-panel p-5">
          <h2 className="text-sm font-semibold text-white">Evidence Snapshot & Retention Policy</h2>
          {ephemeralStorage && (
            <div className="mt-3 rounded-lg border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-200">
              Ephemeral cloud disk active: Incident metadata, timelines, and audit logs persist in
              Neon PostgreSQL, while local disk snapshot capture is disabled until external object
              storage (S3 / R2 / Vercel Blob) is connected.
            </div>
          )}
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-200">
              <span>Incident Snapshot Capture</span>
              <input
                type="checkbox"
                disabled={!canManageConfig || ephemeralStorage}
                checked={policy.snapshot_capture_enabled}
                onChange={(e) =>
                  void handlePolicySave({ snapshot_capture_enabled: e.target.checked })
                }
              />
            </label>
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-200">
              <span>Retention Window (days)</span>
              <input
                type="number"
                min={1}
                max={3650}
                disabled={!canManageConfig}
                value={policy.retention_days}
                onChange={(e) =>
                  void handlePolicySave({ retention_days: Number(e.target.value) || 30 })
                }
                className="w-20 rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-right text-white"
              />
            </label>
            <button
              type="button"
              disabled={!canManageConfig}
              onClick={() => setConfirmPurgeOpen(true)}
              className="flex items-center justify-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Purge Expired Snapshots
            </button>
          </div>
        </div>
      )}

      {/* Administrator User & Role Management */}
      {isAdmin && (
        <div className="glass-panel p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Users className="h-4 w-4 text-blue-400" />
            Role-Based Access Control (Administrator)
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Username</th>
                  <th className="py-2 pr-4">Display Name</th>
                  <th className="py-2 pr-4">Role</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5 pr-4 font-medium text-white">{u.username}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{u.display_name}</td>
                    <td className="py-2.5 pr-4">
                      <select
                        aria-label={`Role for ${u.username}`}
                        value={u.role}
                        onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                        className="rounded border border-slate-700 bg-obsidian-950 px-2 py-1 text-slate-100"
                      >
                        {ROLE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        disabled={u.id === user?.id}
                        onClick={() => void handleStatusToggle(u.id, !u.is_active)}
                        className={`rounded px-2.5 py-1 font-medium disabled:opacity-40 ${
                          u.is_active
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {u.is_active ? "Active" : "Disabled"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Database Optimization, Retention & Archival (Admin) */}
      {isAdmin && retention && (
        <div className="glass-panel p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Database className="h-4 w-4 text-cyan-400" />
              Database Retention, Archival & Optimization
            </div>
            <button
              type="button"
              onClick={handleRunMaintenance}
              className="flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-600/20 px-3 py-1.5 text-xs font-semibold text-blue-200 hover:bg-blue-600/30"
            >
              <Archive className="h-3.5 w-3.5" />
              Run Safe Archival & Cleanup
            </button>
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-200">
              <span>Incident Archive Age (days)</span>
              <input
                type="number"
                min={1}
                max={3650}
                value={retention.incident_archive_days}
                onChange={(e) =>
                  void handleRetentionSave({ incident_archive_days: Number(e.target.value) || 90 })
                }
                className="w-20 rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-right text-white"
              />
            </label>
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-200">
              <span>Audit Log Retention (days)</span>
              <input
                type="number"
                min={7}
                max={3650}
                value={retention.audit_log_retention_days}
                onChange={(e) =>
                  void handleRetentionSave({
                    audit_log_retention_days: Number(e.target.value) || 90,
                  })
                }
                className="w-20 rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-right text-white"
              />
            </label>
            <div className="rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-300">
              <div>
                SQLite Mode:{" "}
                <span className="font-semibold uppercase text-emerald-300">
                  {dbStats?.journal_mode ?? "wal"}
                </span>
              </div>
              <div className="mt-1 text-slate-400">
                Active Indexes: {dbStats?.active_indexes.length ?? 0} · Audit Rows:{" "}
                {dbStats?.table_counts?.audit_logs ?? auditLogs.length}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Security & Operational Audit Trail */}
      {canManageConfig && (
        <div className="glass-panel p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <History className="h-4 w-4 text-blue-400" />
              Security & Configuration Audit Trail
            </div>
            <select
              aria-label="Filter audit logs by category"
              value={auditCategory}
              onChange={(e) => setAuditCategory(e.target.value)}
              className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1 text-xs text-slate-200"
            >
              <option value="">All Categories</option>
              <option value="auth">Authentication & Roles</option>
              <option value="incident">Incident Actions</option>
              <option value="config">Configuration Changes</option>
              <option value="camera">Camera Activity</option>
              <option value="retention">Retention & Archival</option>
            </select>
          </div>
          {auditLogs.length === 0 ? (
            <p className="mt-3 text-xs text-slate-400">No audit records match the selected filter.</p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2 pr-3">Action</th>
                    <th className="py-2 pr-3">Actor</th>
                    <th className="py-2 pr-3">Resource</th>
                    <th className="py-2">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="py-2 pr-3 uppercase text-blue-300">{log.category}</td>
                      <td className="py-2 pr-3 font-medium text-white">{log.action}</td>
                      <td className="py-2 pr-3 text-slate-300">{log.actor_username}</td>
                      <td className="py-2 pr-3 text-slate-400">
                        {log.resource_type}
                        {log.resource_id ? ` #${log.resource_id}` : ""}
                      </td>
                      <td className="py-2 text-slate-500">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmPurgeOpen}
        title="Purge Expired Evidence Snapshots?"
        description="This permanently removes expired snapshot files and database metadata outside your configured retention window."
        confirmLabel="Purge Snapshots"
        onCancel={() => setConfirmPurgeOpen(false)}
        onConfirm={() => {
          setConfirmPurgeOpen(false);
          void handlePurgeExpired();
        }}
      />
    </div>
  );
}
