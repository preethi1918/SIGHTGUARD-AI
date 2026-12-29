import { useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ErrorBanner, LoadingState, SectionHeader } from "./components/StatusStates";
import { ModuleShellPage } from "./pages/ModuleShellPage";
import { api } from "./services/api";
import type { HealthStatus, SystemCapabilities } from "./types";

function InitialDashboard({
  health,
  capabilities,
}: {
  health: HealthStatus | null;
  capabilities: SystemCapabilities | null;
}) {
  return (
    <div className="space-y-6">
      <SectionHeader
        title="SIGHTGUARD AI Overview"
        subtitle="One Camera. Multiple Intelligence Systems. Shared local computer vision architecture."
      />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="metric-card">
          <div className="text-xs text-slate-400">Backend Status</div>
          <div className="mt-1 text-lg font-semibold text-white">
            {health?.status?.toUpperCase() ?? "CHECKING"}
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Database</div>
          <div className="mt-1 text-lg font-semibold text-emerald-400">
            {health?.database_connected ? "SQLite Connected" : "Offline"}
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Active Profile</div>
          <div className="mt-1 truncate text-lg font-semibold text-blue-300">
            {health?.active_profile_slug ?? "—"}
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Registered Profiles</div>
          <div className="mt-1 text-lg font-semibold text-white">
            {capabilities?.available_profiles.length ?? 0}
          </div>
        </div>
      </div>

      <div className="glass-panel p-5">
        <h2 className="text-sm font-semibold text-white">Intelligence Profiles Ready</h2>
        <div className="mt-3 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {capabilities?.available_profiles.map((p) => (
            <div
              key={p.slug}
              className="rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-sm"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-white">{p.name}</span>
                {p.is_active && (
                  <span className="rounded bg-blue-600/30 px-2 py-0.5 text-[11px] text-blue-300">
                    Active
                  </span>
                )}
              </div>
              <p className="mt-1 text-xs text-slate-400">{p.tagline}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [capabilities, setCapabilities] = useState<SystemCapabilities | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFoundation = async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, c] = await Promise.all([api.getHealth(), api.getCapabilities()]);
      setHealth(h);
      setCapabilities(c);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to SIGHTGUARD backend");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadFoundation();
  }, []);

  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Layout health={health}>
        {error && <ErrorBanner message={error} onRetry={loadFoundation} />}
        {loading && !health ? (
          <LoadingState label="Connecting to SIGHTGUARD AI backend..." />
        ) : (
          <Routes>
            <Route
              path="/"
              element={<InitialDashboard health={health} capabilities={capabilities} />}
            />
            <Route
              path="/live"
              element={
                <ModuleShellPage
                  title="Live Camera Monitoring"
                  subtitle="Webcam capture, live overlays, and WebSocket stream"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/profiles"
              element={
                <ModuleShellPage
                  title="Intelligence Profiles"
                  subtitle="Switch and inspect all five shared-engine AI profiles"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/workplace-safety"
              element={
                <ModuleShellPage
                  title="Workplace Safety"
                  subtitle="PPE checks, restricted zones, and safety incident alerts"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/visual-assistance"
              element={
                <ModuleShellPage
                  title="Visual Assistance"
                  subtitle="Grounded scene descriptions, EasyOCR text reading, and voice guidance"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/classroom"
              element={
                <ModuleShellPage
                  title="Classroom Intelligence"
                  subtitle="Occupancy estimation, hand-raising detection, and posture analytics"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/activity"
              element={
                <ModuleShellPage
                  title="Human Activity Intelligence"
                  subtitle="Temporal activity recognition, durations, and anomaly detection"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/cv-lab"
              element={
                <ModuleShellPage
                  title="Computer Vision Lab"
                  subtitle="Inspect raw object detection, pose landmarks, tracking, and OCR"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/events"
              element={
                <ModuleShellPage
                  title="Event & Incident History"
                  subtitle="Persisted detection events and safety incident resolution log"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/assistant"
              element={
                <ModuleShellPage
                  title="AI Assistant"
                  subtitle="Context-grounded SIGHTGUARD chatbot with voice input and TTS"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/analytics"
              element={
                <ModuleShellPage
                  title="Analytics & Reports"
                  subtitle="Charts and metrics computed directly from SQLite records"
                  capabilities={capabilities}
                />
              }
            />
            <Route
              path="/settings"
              element={
                <ModuleShellPage
                  title="Privacy & Settings"
                  subtitle="Explicit consent controls, evidence deletion, and responsible AI disclosures"
                  capabilities={capabilities}
                />
              }
            />
          </Routes>
        )}
      </Layout>
    </BrowserRouter>
  );
}

export default App;
