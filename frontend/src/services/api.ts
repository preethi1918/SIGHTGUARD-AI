import type {
  CameraDevice,
  CameraStatus,
  HealthStatus,
  LiveFrameTelemetry,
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
};
