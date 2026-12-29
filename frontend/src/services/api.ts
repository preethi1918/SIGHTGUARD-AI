import type {
  AlertNotificationItem,
  AnalyticsOverview,
  BehaviourConfig,
  BehaviourEventNotification,
  BehaviourIncident,
  CameraDevice,
  CameraFleetHealth,
  CameraStatus,
  ConsentRecordItem,
  EvidencePolicy,
  HealthStatus,
  IncidentDetail,
  LiveFrameTelemetry,
  NotificationSetting,
  RegisteredCamera,
  SafetyProfileConfig,
  SystemCapabilities,
  VisionStatus,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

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
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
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

export function buildWsUrl(path: string): string {
  const explicitWs = import.meta.env.VITE_WS_BASE_URL as string | undefined;
  if (explicitWs) {
    return `${explicitWs.replace(/\/$/, "")}${path}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${path}`;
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
  getIncidentPdfUrl: (id: number | string) => `${API_BASE}/api/incidents/${id}/report.pdf`,
  getIncidentsCsvUrl: () => `${API_BASE}/api/incidents/export.csv`,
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
  getEvidenceFileUrl: (evidenceId: number) => `${API_BASE}/api/evidence/${evidenceId}/file`,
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
    return `${API_BASE}/api/analytics/report.csv${qs ? `?${qs}` : ""}`;
  },
  getAnalyticsJsonUrl: (startDate?: string, endDate?: string) => {
    const q = new URLSearchParams();
    if (startDate) q.set("start_date", startDate);
    if (endDate) q.set("end_date", endDate);
    const qs = q.toString();
    return `${API_BASE}/api/analytics/report.json${qs ? `?${qs}` : ""}`;
  },
};
