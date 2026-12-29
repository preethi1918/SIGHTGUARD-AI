import type {
  AlertNotificationItem,
  AnalyticsOverview,
  AuditLogItem,
  AuthUser,
  BehaviourConfig,
  BehaviourEventNotification,
  BehaviourIncident,
  CameraDevice,
  CameraFleetHealth,
  CameraStatus,
  ConsentRecordItem,
  DatabaseStats,
  DataRetentionPolicy,
  EvidencePolicy,
  HealthStatus,
  IncidentDetail,
  LiveFrameTelemetry,
  MaintenanceResult,
  NotificationSetting,
  RegisteredCamera,
  SafetyProfileConfig,
  SystemCapabilities,
  TokenResponse,
  UserRole,
  VisionPerformanceMetrics,
  VisionStatus,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
export const AUTH_TOKEN_STORAGE_KEY = "sightguard_access_token";

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string): void {
  try {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage quota / restricted context errors
  }
}

export function clearStoredToken(): void {
  try {
    window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

function appendAuthQueryToken(url: string): string {
  const token = getStoredToken();
  if (!token) return url;
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}token=${encodeURIComponent(token)}`;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers,
    });
  } catch {
    throw new ApiError(
      "Backend service is waking up or temporarily unreachable. Please retry in a few seconds.",
      503
    );
  }

  if (!response.ok) {
    if (
      response.status === 401 &&
      !path.startsWith("/api/auth/login") &&
      !path.startsWith("/api/auth/register")
    ) {
      clearStoredToken();
      window.dispatchEvent(new CustomEvent("sightguard:unauthorized"));
    }
    let message =
      response.status === 502 || response.status === 503 || response.status === 504
        ? `Backend service is starting up (HTTP ${response.status}). Wait ~30 seconds for free-tier cold start and retry.`
        : `Request failed (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data?.detail) message = data.detail;
    } catch {
      // keep fallback HTTP error text
    }
    throw new ApiError(message, response.status);
  }

  return (await response.json()) as T;
}

export function resolveWsUrl(
  path: string,
  explicitWs?: string,
  apiBase: string = API_BASE
): string {
  const cleanExplicit = explicitWs?.trim();
  if (cleanExplicit) {
    const normalized = cleanExplicit
      .replace(/\/$/, "")
      .replace(/^https:\/\//i, "wss://")
      .replace(/^http:\/\//i, "ws://");
    return appendAuthQueryToken(`${normalized}${path}`);
  }
  const cleanApi = apiBase.trim();
  if (cleanApi) {
    try {
      const parsed = new URL(cleanApi);
      const wsProto = parsed.protocol === "https:" ? "wss:" : "ws:";
      return appendAuthQueryToken(`${wsProto}//${parsed.host}${path}`);
    } catch {
      // Fallback to browser origin if relative API_BASE is used
    }
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return appendAuthQueryToken(`${protocol}//${window.location.host}${path}`);
}

export function buildWsUrl(path: string): string {
  const explicitWs = import.meta.env.VITE_WS_BASE_URL as string | undefined;
  return resolveWsUrl(path, explicitWs, API_BASE);
}

export const api = {
  getHealth: () => apiRequest<HealthStatus>("/api/health"),
  getCapabilities: () => apiRequest<SystemCapabilities>("/api/system/capabilities"),
  getCameraDevices: () => apiRequest<CameraDevice[]>("/api/camera/devices"),
  getCameraStatus: () => apiRequest<CameraStatus>("/api/camera/status"),
  startCamera: (payload: {
    source: "browser_webcam" | "opencv_webcam" | "synthetic_test";
    device_index?: number;
    device_label?: string;
  }) =>
    apiRequest<CameraStatus>("/api/camera/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopCamera: () =>
    apiRequest<CameraStatus>("/api/camera/stop", {
      method: "POST",
    }),
  analyzeFrame: (frameJpeg: string, includeFrameJpeg = false) =>
    apiRequest<LiveFrameTelemetry>("/api/camera/analyze-frame", {
      method: "POST",
      body: JSON.stringify({
        frame_jpeg: frameJpeg,
        include_frame_jpeg: includeFrameJpeg,
      }),
    }),
  getVisionStatus: () => apiRequest<VisionStatus>("/api/vision/status"),
  updateVisionConfig: (payload: {
    confidence_threshold?: number;
    presence_threshold?: number;
    tracking_threshold?: number;
    num_poses?: number;
  }) =>
    apiRequest<VisionStatus>("/api/vision/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reloadVisionModel: () =>
    apiRequest<VisionStatus>("/api/vision/reload", {
      method: "POST",
    }),
  getBehaviourConfig: () => apiRequest<BehaviourConfig>("/api/behaviour/config"),
  updateBehaviourConfig: (payload: Partial<BehaviourConfig>) =>
    apiRequest<BehaviourConfig>("/api/behaviour/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getBehaviourIncidents: (params?: { risk_level?: string; status?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.risk_level) query.set("risk_level", params.risk_level);
    if (params?.status) query.set("status", params.status);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return apiRequest<BehaviourIncident[]>(`/api/behaviour/incidents${qs ? `?${qs}` : ""}`);
  },
  acknowledgeBehaviourIncident: (incidentId: number, acknowledgedBy = "local_operator") =>
    apiRequest<BehaviourIncident>(`/api/behaviour/incidents/${incidentId}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    }),
  resolveBehaviourIncident: (incidentId: number) =>
    apiRequest<BehaviourIncident>(`/api/behaviour/incidents/${incidentId}/resolve`, {
      method: "POST",
    }),
  getRecentBehaviourEvents: (limit = 20) =>
    apiRequest<BehaviourEventNotification[]>(`/api/behaviour/events?limit=${limit}`),
  getNotifications: (params?: { severity?: string; status?: string; camera_id?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.severity) query.set("severity", params.severity);
    if (params?.status) query.set("status", params.status);
    if (params?.camera_id) query.set("camera_id", params.camera_id);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return apiRequest<AlertNotificationItem[]>(`/api/notifications${qs ? `?${qs}` : ""}`);
  },
  getUnreadNotificationCount: () =>
    apiRequest<{ unread_count: number }>("/api/notifications/unread-count"),
  markAllNotificationsRead: () =>
    apiRequest<{ updated: number }>("/api/notifications/mark-read", { method: "POST" }),
  acknowledgeNotification: (id: number, acknowledgedBy = "local_operator") =>
    apiRequest<AlertNotificationItem>(`/api/notifications/${id}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    }),
  resolveNotification: (id: number) =>
    apiRequest<AlertNotificationItem>(`/api/notifications/${id}/resolve`, {
      method: "POST",
    }),
  getNotificationSettings: () => apiRequest<NotificationSetting>("/api/notifications/settings"),
  updateNotificationSettings: (payload: Partial<NotificationSetting>) =>
    apiRequest<NotificationSetting>("/api/notifications/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getIncidentDetail: (id: number | string) =>
    apiRequest<IncidentDetail>(`/api/incidents/${id}`),
  updateIncidentNotes: (id: number | string, resolutionNotes: string) =>
    apiRequest<IncidentDetail>(`/api/incidents/${id}/notes`, {
      method: "POST",
      body: JSON.stringify({ resolution_notes: resolutionNotes }),
    }),
  resolveIncidentWithNotes: (id: number | string, resolutionNotes?: string) =>
    apiRequest<IncidentDetail>(`/api/incidents/${id}/resolve`, {
      method: "POST",
      body: resolutionNotes ? JSON.stringify({ resolution_notes: resolutionNotes }) : undefined,
    }),
  getIncidentPdfUrl: (id: number | string) =>
    appendAuthQueryToken(`${API_BASE}/api/incidents/${id}/report.pdf`),
  getIncidentsCsvUrl: () => appendAuthQueryToken(`${API_BASE}/api/incidents/export.csv`),
  getEvidencePolicy: () => apiRequest<EvidencePolicy>("/api/evidence/policy"),
  updateEvidencePolicy: (payload: Partial<EvidencePolicy>) =>
    apiRequest<EvidencePolicy>("/api/evidence/policy", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getConsents: () => apiRequest<ConsentRecordItem[]>("/api/evidence/consents"),
  updateConsent: (purpose: string, granted: boolean) =>
    apiRequest<ConsentRecordItem>(`/api/evidence/consents/${purpose}`, {
      method: "POST",
      body: JSON.stringify({ granted }),
    }),
  getEvidenceFileUrl: (evidenceId: number) =>
    appendAuthQueryToken(`${API_BASE}/api/evidence/${evidenceId}/file`),
  deleteEvidence: (evidenceId: number) =>
    apiRequest<{ deleted: boolean }>(`/api/evidence/${evidenceId}`, { method: "DELETE" }),
  purgeExpiredEvidence: (retentionDays?: number) =>
    apiRequest<{ purged: number }>(
      `/api/evidence/purge-expired${retentionDays !== undefined ? `?retention_days=${retentionDays}` : ""}`,
      { method: "POST" }
    ),
  listCameras: () => apiRequest<RegisteredCamera[]>("/api/cameras"),
  getCameraFleetHealth: () => apiRequest<CameraFleetHealth>("/api/cameras/health"),
  registerCamera: (payload: {
    camera_id: string;
    name: string;
    location: string;
    source_type: "browser_webcam" | "opencv_webcam" | "synthetic_test";
    device_index?: number;
  }) =>
    apiRequest<RegisteredCamera>("/api/cameras", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  enableCamera: (cameraId: string) =>
    apiRequest<RegisteredCamera>(`/api/cameras/${cameraId}/enable`, { method: "POST" }),
  disableCamera: (cameraId: string) =>
    apiRequest<RegisteredCamera>(`/api/cameras/${cameraId}/disable`, { method: "POST" }),
  startRegisteredCamera: (cameraId: string) =>
    apiRequest<RegisteredCamera>(`/api/cameras/${cameraId}/start`, { method: "POST" }),
  stopRegisteredCamera: (cameraId: string) =>
    apiRequest<RegisteredCamera>(`/api/cameras/${cameraId}/stop`, { method: "POST" }),
  deleteCamera: (cameraId: string) =>
    apiRequest<{ deleted: boolean }>(`/api/cameras/${cameraId}`, { method: "DELETE" }),
  getCameraIncidents: (cameraId: string) =>
    apiRequest<BehaviourIncident[]>(`/api/cameras/${cameraId}/incidents`),
  listSafetyProfiles: () => apiRequest<SafetyProfileConfig[]>("/api/profiles"),
  getActiveSafetyProfile: () => apiRequest<SafetyProfileConfig>("/api/profiles/active"),
  selectSafetyProfile: (slug: string) =>
    apiRequest<SafetyProfileConfig>(`/api/profiles/${slug}/select`, { method: "POST" }),
  updateSafetyProfile: (
    slug: string,
    payload: {
      description?: string;
      rules_json?: Partial<SafetyProfileConfig["rules_json"]>;
      alert_rules_json?: Partial<SafetyProfileConfig["alert_rules_json"]>;
    }
  ) =>
    apiRequest<SafetyProfileConfig>(`/api/profiles/${slug}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getAnalyticsOverview: (startDate?: string, endDate?: string) => {
    const q = new URLSearchParams();
    if (startDate) q.set("start_date", startDate);
    if (endDate) q.set("end_date", endDate);
    const qs = q.toString();
    return apiRequest<AnalyticsOverview>(`/api/analytics/overview${qs ? `?${qs}` : ""}`);
  },
  getAnalyticsCsvUrl: (startDate?: string, endDate?: string) => {
    const q = new URLSearchParams();
    if (startDate) q.set("start_date", startDate);
    if (endDate) q.set("end_date", endDate);
    const qs = q.toString();
    return appendAuthQueryToken(`${API_BASE}/api/analytics/report.csv${qs ? `?${qs}` : ""}`);
  },
  getAnalyticsJsonUrl: (startDate?: string, endDate?: string) => {
    const q = new URLSearchParams();
    if (startDate) q.set("start_date", startDate);
    if (endDate) q.set("end_date", endDate);
    const qs = q.toString();
    return appendAuthQueryToken(`${API_BASE}/api/analytics/report.json${qs ? `?${qs}` : ""}`);
  },
  getBootstrapStatus: () =>
    apiRequest<{ has_registered_users: boolean }>("/api/auth/bootstrap-status"),
  registerUser: (payload: {
    username: string;
    display_name: string;
    password: string;
    role?: UserRole;
  }) =>
    apiRequest<TokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  loginUser: (payload: { username: string; password: string }) =>
    apiRequest<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logoutUser: () =>
    apiRequest<{ status: string; username: string }>("/api/auth/logout", {
      method: "POST",
    }),
  getMe: () => apiRequest<AuthUser>("/api/auth/me"),
  listUsers: () => apiRequest<AuthUser[]>("/api/auth/users"),
  updateUserRole: (userId: number, role: UserRole) =>
    apiRequest<AuthUser>(`/api/auth/users/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),
  updateUserStatus: (userId: number, isActive: boolean) =>
    apiRequest<AuthUser>(`/api/auth/users/${userId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: isActive }),
    }),
  getAuditLogs: (params?: { category?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.category) q.set("category", params.category);
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiRequest<AuditLogItem[]>(`/api/audit/logs${qs ? `?${qs}` : ""}`);
  },
  getDatabaseStats: () => apiRequest<DatabaseStats>("/api/audit/stats"),
  getDataRetentionPolicy: () => apiRequest<DataRetentionPolicy>("/api/audit/retention"),
  updateDataRetentionPolicy: (payload: Partial<DataRetentionPolicy>) =>
    apiRequest<DataRetentionPolicy>("/api/audit/retention", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  runDatabaseMaintenance: (archiveOlderThanDays?: number) => {
    const qs =
      archiveOlderThanDays !== undefined
        ? `?archive_older_than_days=${archiveOlderThanDays}`
        : "";
    return apiRequest<MaintenanceResult>(`/api/audit/maintenance${qs}`, { method: "POST" });
  },
  getVisionPerformance: () => apiRequest<VisionPerformanceMetrics>("/api/vision/performance"),
  updateVisionPerformance: (payload: {
    sample_every_n_frames?: number;
    max_processing_width?: number;
    max_processing_height?: number;
    min_inference_interval_ms?: number;
    max_inflight_frames?: number;
    consecutive_error_recovery_threshold?: number;
  }) =>
    apiRequest<VisionPerformanceMetrics>("/api/vision/performance", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
};
