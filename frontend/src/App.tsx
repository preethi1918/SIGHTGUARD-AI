import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { ErrorBanner, LoadingState, SectionHeader } from "./components/StatusStates";
import { AuthProvider } from "./context/AuthContext";
import { AnalyticsReports } from "./pages/AnalyticsReports";
import { CamerasPage } from "./pages/CamerasPage";
import { ComputerVisionLab } from "./pages/ComputerVisionLab";
import { EventHistory } from "./pages/EventHistory";
import { IncidentDetail } from "./pages/IncidentDetail";
import { IntelligenceProfiles } from "./pages/IntelligenceProfiles";
import { LiveMonitoring } from "./pages/LiveMonitoring";
import { LoginPage } from "./pages/LoginPage";
import { ModuleShellPage } from "./pages/ModuleShellPage";
import { PrivacySettings } from "./pages/PrivacySettings";
import { WorkplaceSafety } from "./pages/WorkplaceSafety";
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

function ProtectedWorkspace() {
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
              <ProtectedRoute
                allowedRoles={["administrator", "security_manager", "monitoring_operator"]}
              >
                <LiveMonitoring />
              </ProtectedRoute>
            }
          />
          <Route path="/cameras" element={<CamerasPage />} />
          <Route path="/profiles" element={<IntelligenceProfiles />} />
          <Route path="/workplace-safety" element={<WorkplaceSafety />} />
          <Route path="/incidents/:id" element={<IncidentDetail />} />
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
              <ProtectedRoute
                allowedRoles={["administrator", "security_manager", "monitoring_operator"]}
              >
                <ComputerVisionLab />
              </ProtectedRoute>
            }
          />
          <Route path="/events" element={<EventHistory />} />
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
          <Route path="/analytics" element={<AnalyticsReports />} />
          <Route path="/settings" element={<PrivacySettings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      )}
    </Layout>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/*"
            element={
              <ProtectedRoute>
                <ProtectedWorkspace />
              </ProtectedRoute>
            }
          />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
