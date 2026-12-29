import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  FileDown,
  Save,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { IncidentDetail as IncidentDetailType } from "../types";

export function IncidentDetail() {
  const { id } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<IncidentDetailType | null>(null);
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getIncidentDetail(id);
      setDetail(data);
      setNotes(data.resolution_notes ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incident details.");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const handleSaveNotes = async () => {
    if (!id || !notes.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateIncidentNotes(id, notes.trim());
      setDetail(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save resolution notes.");
    } finally {
      setSaving(false);
    }
  };

  const handleResolve = async () => {
    if (!id) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.resolveIncidentWithNotes(id, notes.trim() || undefined);
      setDetail(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve incident.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteEvidence = async (evidenceId: number) => {
    try {
      await api.deleteEvidence(evidenceId);
      await loadDetail();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete evidence snapshot.");
    }
  };

  if (loading && !detail) {
    return <LoadingState label="Loading incident report and timeline..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title={`Incident #${detail?.id ?? id ?? ""}`}
        subtitle="Chronological incident timeline, resolution notes, PDF reporting, and consent-gated evidence."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/workplace-safety" className="btn-secondary">
              <ArrowLeft className="h-4 w-4" />
              Back to Incidents
            </Link>
            {detail && (
              <a
                href={api.getIncidentPdfUrl(detail.id)}
                target="_blank"
                rel="noreferrer"
                className="btn-primary"
              >
                <FileDown className="h-4 w-4" />
                Download PDF Report
              </a>
            )}
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadDetail} />}

      {detail && (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-7">
            <div className="glass-panel p-5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono font-semibold ${
                      detail.risk_level === "HIGH"
                        ? "bg-rose-500/20 text-rose-300"
                        : detail.risk_level === "MEDIUM"
                          ? "bg-amber-500/20 text-amber-300"
                          : "bg-sky-500/20 text-sky-300"
                    }`}
                  >
                    {detail.risk_level} RISK
                  </span>
                  <span className="text-sm font-semibold text-white">
                    {detail.incident_type.replace(/_/g, " ")}
                  </span>
                </div>
                <span className="font-mono text-slate-300">Status: {detail.status}</span>
              </div>

              <p className="mt-3 text-sm text-slate-200">{detail.summary}</p>

              <dl className="mt-4 grid grid-cols-2 gap-3 rounded-lg border border-slate-800 bg-obsidian-950/70 p-3">
                <div>
                  <dt className="text-slate-400">Camera ID</dt>
                  <dd className="mt-0.5 font-mono text-blue-300">{detail.camera_id}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Detection Confidence</dt>
                  <dd className="mt-0.5 font-mono text-white">
                    {(detail.confidence * 100).toFixed(1)}%
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Timestamp</dt>
                  <dd className="mt-0.5 text-slate-200">
                    {new Date(detail.created_at).toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Verification</dt>
                  <dd className="mt-0.5 text-amber-300">
                    {detail.requires_verification ? "Human Verification Required" : "Logged"}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="glass-panel space-y-3 p-5 text-xs">
              <h2 className="text-sm font-semibold text-white">Resolution Notes</h2>
              <textarea
                rows={4}
                placeholder="Enter verification observations, action taken, or false-positive notes..."
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-obsidian-950 p-3 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={saving || !notes.trim()}
                  onClick={() => void handleSaveNotes()}
                  className="btn-secondary"
                >
                  <Save className="h-4 w-4" />
                  Save Notes
                </button>
                {detail.status !== "resolved" && (
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void handleResolve()}
                    className="btn-primary"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Resolve Incident
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-6 lg:col-span-5">
            {/* Timeline */}
            <div className="glass-panel p-5">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <Clock className="h-4 w-4 text-blue-400" />
                Incident Timeline
              </h2>
              <ul className="mt-4 space-y-3 border-l border-slate-800 pl-4 text-xs">
                {detail.timeline.map((entry) => (
                  <li key={entry.id} className="relative">
                    <span className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full bg-blue-500" />
                    <div className="flex items-center justify-between text-[11px] text-slate-400">
                      <span className="font-semibold text-blue-300">{entry.action}</span>
                      <span>{new Date(entry.created_at).toLocaleTimeString()}</span>
                    </div>
                    <p className="mt-0.5 text-slate-200">{entry.note}</p>
                    <div className="text-[10px] text-slate-500">Actor: {entry.actor}</div>
                  </li>
                ))}
              </ul>
            </div>

            {/* Consent-Gated Evidence */}
            <div className="glass-panel p-5 text-xs">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
                Consent-Gated Snapshots ({detail.evidence_items.length})
              </h2>
              {detail.evidence_items.length === 0 ? (
                <p className="mt-2 text-slate-400">
                  No snapshots stored. Incident snapshots require explicit consent and snapshot
                  capture opt-in in Privacy & Settings. Continuous video is never recorded.
                </p>
              ) : (
                <div className="mt-3 space-y-3">
                  {detail.evidence_items.map((ev) => (
                    <div
                      key={ev.id}
                      className="rounded-lg border border-slate-800 bg-obsidian-950 p-3"
                    >
                      <img
                        src={api.getEvidenceFileUrl(ev.id)}
                        alt={`Incident snapshot ${ev.id}`}
                        className="mb-2 max-h-40 w-full rounded object-contain"
                      />
                      <div className="flex items-center justify-between text-[11px] text-slate-400">
                        <span>{ev.file_size_bytes} bytes</span>
                        <button
                          type="button"
                          onClick={() => void handleDeleteEvidence(ev.id)}
                          className="inline-flex items-center gap-1 text-rose-400 hover:text-rose-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Delete Snapshot
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
