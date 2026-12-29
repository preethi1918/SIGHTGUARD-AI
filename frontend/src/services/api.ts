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
  getHealth: () => apiRequest<import("../types").HealthStatus>("/api/health"),
  getCapabilities: () =>
    apiRequest<import("../types").SystemCapabilities>("/api/system/capabilities"),
};
