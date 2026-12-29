import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AUTH_TOKEN_STORAGE_KEY, apiRequest, resolveWsUrl } from "../services/api";

describe("Option A Frontend Production & Cold-Start Resilience", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("derives wss:// automatically from HTTPS VITE_API_BASE_URL when VITE_WS_BASE_URL is unset", () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "prod-token");
    const derived = resolveWsUrl("/ws/stream", "", "https://sightguard-ai-backend.onrender.com");
    expect(derived).toBe(
      "wss://sightguard-ai-backend.onrender.com/ws/stream?token=prod-token"
    );

    const normalizedExplicit = resolveWsUrl(
      "/ws/stream/cam-1",
      "https://sightguard-ai-backend.onrender.com/",
      ""
    );
    expect(normalizedExplicit).toBe(
      "wss://sightguard-ai-backend.onrender.com/ws/stream/cam-1?token=prod-token"
    );
  });

  it("surfaces helpful cold-start error notice on 503 or network rejection", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch"))
    );

    await expect(apiRequest("/api/health")).rejects.toThrow(/waking up or temporarily unreachable/i);

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("Service starting", { status: 503 }))
    );

    await expect(apiRequest("/api/health")).rejects.toThrow(/cold start/i);
  });

  it("renders ephemeral storage notice on PrivacySettings when ephemeral_filesystem is active", async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "admin-tok");
    window.history.pushState({}, "", "/settings");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me")) {
          return new Response(
            JSON.stringify({
              id: 1,
              username: "cloud_admin",
              display_name: "Cloud Admin",
              role: "administrator",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/system/capabilities")) {
          return new Response(
            JSON.stringify({
              app_name: "SIGHTGUARD AI",
              version: "1.0.0",
              local_processing_only: true,
              continuous_recording_enabled: false,
              external_upload_allowed: false,
              facial_recognition_enabled: false,
              biometric_identification_enabled: false,
              ephemeral_filesystem: true,
              evidence_snapshot_storage: "disabled_ephemeral_disk",
              installed_packages: { opencv: true, mediapipe: true },
              limitations: [],
              available_profiles: [],
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/evidence/policy")) {
          return new Response(
            JSON.stringify({
              snapshot_capture_enabled: false,
              retention_days: 30,
              auto_purge_enabled: true,
              updated_at: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/health")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              app_name: "SIGHTGUARD AI",
              version: "1.0.0",
              environment: "production",
              database_connected: true,
              active_profile_slug: "workplace_safety",
              timestamp: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/notifications/unread-count")) {
          return new Response(JSON.stringify({ unread_count: 0 }), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Ephemeral cloud disk active/i)).toBeInTheDocument();
    });
  });
});
