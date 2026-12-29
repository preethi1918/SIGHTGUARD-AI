import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { DashboardSkeleton, ErrorBanner } from "./components/StatusStates";
import { AuthProvider } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { AnalyticsReports } from "./pages/AnalyticsReports";
import { CamerasPage } from "./pages/CamerasPage";
import { ComputerVisionLab } from "./pages/ComputerVisionLab";
import { Dashboard } from "./pages/Dashboard";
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
        <DashboardSkeleton cards={4} />
      ) : (
        <Routes>
          <Route
            path="/"
            element={<Dashboard health={health} capabilities={capabilities} />}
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
    <ThemeProvider>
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
    </ThemeProvider>
  );
}

export default App;
