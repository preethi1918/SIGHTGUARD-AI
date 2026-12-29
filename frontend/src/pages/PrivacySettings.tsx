import { useCallback, useEffect, useState } from "react";
import { ShieldCheck, Trash2, Users } from "lucide-react";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import type { AuthUser, ConsentRecordItem, EvidencePolicy, UserRole } from "../types";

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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [c, p] = await Promise.all([api.getConsents(), api.getEvidencePolicy()]);
      setConsents(c);
      setPolicy(p);
      if (isAdmin) {
        const list = await api.listUsers();
        setUsers(list);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load privacy and access settings");
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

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
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-200">
              <span>Incident Snapshot Capture</span>
              <input
                type="checkbox"
                disabled={!canManageConfig}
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
              onClick={handlePurgeExpired}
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
    </div>
  );
}
