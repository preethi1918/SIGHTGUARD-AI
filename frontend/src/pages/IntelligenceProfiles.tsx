import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Layers, Save, ShieldCheck } from "lucide-react";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { SafetyProfileConfig } from "../types";

export function IntelligenceProfiles() {
  const [profiles, setProfiles] = useState<SafetyProfileConfig[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>("workplace_safety");
  const [draft, setDraft] = useState<SafetyProfileConfig | null>(null);
  const [polygonText, setPolygonText] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadProfiles = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listSafetyProfiles();
      setProfiles(list);
      const active = list.find((p) => p.is_active) ?? list[0];
      if (active) {
        setSelectedSlug((prev) => (list.some((p) => p.slug === prev) ? prev : active.slug));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load safety profiles.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProfiles();
  }, [loadProfiles]);

  useEffect(() => {
    const found = profiles.find((p) => p.slug === selectedSlug) ?? profiles[0] ?? null;
    if (found) {
      setDraft(JSON.parse(JSON.stringify(found)) as SafetyProfileConfig);
      setPolygonText(JSON.stringify(found.rules_json?.restricted_zone_polygon ?? []));
    }
  }, [profiles, selectedSlug]);

  const handleActivate = async (slug: string) => {
    setSaving(true);
    setError(null);
    try {
      await api.selectSafetyProfile(slug);
      setSelectedSlug(slug);
      await loadProfiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to activate safety profile.");
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    if (!draft) return;
    setSaving(true);
    setError(null);
    try {
      const parsedPoly = JSON.parse(polygonText) as number[][];
      const updated = await api.updateSafetyProfile(draft.slug, {
        description: draft.description,
        rules_json: {
          ...draft.rules_json,
          restricted_zone_polygon: parsedPoly,
        },
        alert_rules_json: draft.alert_rules_json,
      });
      setProfiles((prev) => prev.map((p) => (p.slug === updated.slug ? updated : p)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid profile configuration.");
    } finally {
      setSaving(false);
    }
  };

  if (loading && profiles.length === 0) {
    return <LoadingState label="Loading configurable AI safety profiles..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="AI Safety Monitoring Profiles"
        subtitle="Select and tune Workplace, Campus, Healthcare, and Public Space safety profiles over observable behaviours."
        actions={
          <button
            type="button"
            disabled={saving || !draft}
            onClick={() => void handleSave()}
            className="btn-primary"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save Profile Configuration"}
          </button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadProfiles} />}

      <div className="flex items-center gap-3 rounded-xl border border-emerald-500/30 bg-emerald-950/20 px-4 py-3 text-xs text-emerald-200">
        <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-400" />
        <span>
          Profiles configure observable safety behaviours only (fall candidates, restricted zones,
          loitering, rapid motion). Identity, emotion, intent, and protected traits are never inferred.
        </span>
      </div>

      {/* 4 Profile Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {profiles.map((p) => (
          <div
            key={p.slug}
            data-testid={`profile-card-${p.slug}`}
            onClick={() => setSelectedSlug(p.slug)}
            className={`cursor-pointer rounded-xl border p-4 transition-colors ${
              selectedSlug === p.slug
                ? "border-blue-500 bg-blue-950/25"
                : "border-slate-800 bg-obsidian-900/80 hover:border-slate-700"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-white text-sm">
                <Layers className="h-4 w-4 text-blue-400" />
                <span>{p.name}</span>
              </div>
              {p.is_active && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  <CheckCircle2 className="h-3 w-3" />
                  Active
                </span>
              )}
            </div>
            <p className="mt-2 text-xs text-slate-400 line-clamp-2">{p.description}</p>
            <div className="mt-3">
              <button
                type="button"
                disabled={p.is_active || saving}
                onClick={(e) => {
                  e.stopPropagation();
                  void handleActivate(p.slug);
                }}
                className={p.is_active ? "btn-secondary w-full text-xs opacity-60" : "btn-primary w-full text-xs"}
              >
                {p.is_active ? "Currently Active" : `Activate ${p.name}`}
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Profile Editor */}
      {draft && (
        <div className="glass-panel grid gap-6 p-5 lg:grid-cols-12 text-xs">
          <div className="space-y-4 lg:col-span-7">
            <h2 className="text-sm font-semibold text-white">
              Behaviour Rules: {draft.name}
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Fall Candidate Detection</span>
                <input
                  type="checkbox"
                  checked={draft.rules_json.fall_detection_enabled}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: { ...draft.rules_json, fall_detection_enabled: e.target.checked },
                    })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Restricted Zone Monitoring</span>
                <input
                  type="checkbox"
                  checked={draft.rules_json.restricted_zone_enabled}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: { ...draft.rules_json, restricted_zone_enabled: e.target.checked },
                    })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Loitering Detection</span>
                <input
                  type="checkbox"
                  checked={draft.rules_json.loitering_detection_enabled}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: { ...draft.rules_json, loitering_detection_enabled: e.target.checked },
                    })
                  }
                />
              </label>
              <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
                <span>Movement Anomaly Sensitivity</span>
                <input
                  type="checkbox"
                  checked={draft.rules_json.unusual_movement_enabled}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: { ...draft.rules_json, unusual_movement_enabled: e.target.checked },
                    })
                  }
                />
              </label>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-slate-400">Fall Confidence Min</label>
                <input
                  type="number"
                  min={0.1}
                  max={0.99}
                  step={0.05}
                  value={draft.rules_json.fall_confidence_threshold}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: {
                        ...draft.rules_json,
                        fall_confidence_threshold: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400">Loitering Threshold (s)</label>
                <input
                  type="number"
                  min={1}
                  max={3600}
                  value={draft.rules_json.loitering_duration_seconds}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: {
                        ...draft.rules_json,
                        loitering_duration_seconds: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400">Anomaly Speed Threshold</label>
                <input
                  type="number"
                  min={0.1}
                  max={3.0}
                  step={0.02}
                  value={draft.rules_json.unusual_speed_threshold}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      rules_json: {
                        ...draft.rules_json,
                        unusual_speed_threshold: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-400">Restricted Zone Polygon Coordinates</label>
              <textarea
                rows={2}
                value={polygonText}
                onChange={(e) => setPolygonText(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 p-2 font-mono text-[11px] text-sky-200"
              />
            </div>
          </div>

          <div className="space-y-4 lg:col-span-5">
            <h2 className="text-sm font-semibold text-white">Profile Alert Routing Rules</h2>
            <div>
              <label className="block text-slate-400">Minimum Alert Severity</label>
              <select
                value={draft.alert_rules_json.min_severity}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    alert_rules_json: { ...draft.alert_rules_json, min_severity: e.target.value },
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
              </select>
            </div>
            <label className="flex items-center justify-between rounded-lg border border-slate-800 bg-obsidian-950/60 p-2.5">
              <span>Enable Alert Sound on Trigger</span>
              <input
                type="checkbox"
                checked={draft.alert_rules_json.sound_enabled}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    alert_rules_json: { ...draft.alert_rules_json, sound_enabled: e.target.checked },
                  })
                }
              />
            </label>
            <div>
              <label className="block text-slate-400">Alert Cooldown (seconds)</label>
              <input
                type="number"
                min={0}
                max={3600}
                value={draft.alert_rules_json.cooldown_seconds}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    alert_rules_json: {
                      ...draft.alert_rules_json,
                      cooldown_seconds: Number(e.target.value),
                    },
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
