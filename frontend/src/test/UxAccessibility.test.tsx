import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { THEME_STORAGE_KEY } from "../context/ThemeContext";
import { AUTH_TOKEN_STORAGE_KEY } from "../services/api";
import { CamerasPage } from "../pages/CamerasPage";

class UxMockWebSocket {
  static OPEN = 1;
  readyState = 1;
  close() {}
}

describe("Commit 13 Responsive UX, Themes, Confirmation Dialogs, and Accessibility", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "ux-admin-token");
    window.history.pushState({}, "", "/");
    document.documentElement.className = "";
    vi.stubGlobal("WebSocket", UxMockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("supports dark/light theme toggling, skip link, mobile drawer Escape key, and Dashboard real state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me")) {
          return new Response(
            JSON.stringify({
              id: 1,
              username: "ux_admin",
              display_name: "UX Admin",
              role: "administrator",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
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
              environment: "test",
              database_connected: true,
              active_profile_slug: "workplace_safety",
              timestamp: "2026-12-29T12:00:00Z",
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
              installed_packages: { opencv: true, mediapipe: true },
              limitations: [],
              available_profiles: [],
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/analytics/overview")) {
          return new Response(
            JSON.stringify({
              start_date: null,
              end_date: null,
              total_incidents: 0,
              resolved_incidents: 0,
              pending_incidents: 0,
              acknowledged_incidents: 0,
              risk_distribution: [],
              trends_by_date: [],
              camera_analytics: [],
              event_type_distribution: [],
              monitoring_uptime_seconds: 0,
              total_sessions: 0,
              active_sessions: 0,
              total_frames_processed: 0,
              avg_stream_fps: 0,
              performance_metrics: {
                avg_inference_ms: 0,
                latest_inference_ms: 0,
                inference_fps: 0,
                frames_analyzed: 0,
                avg_detection_confidence: 0,
                model_loaded: false,
              },
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/cameras/health")) {
          return new Response(
            JSON.stringify({
              total_cameras: 1,
              active_cameras: 0,
              degraded_cameras: 0,
              disabled_cameras: 0,
              cameras: [],
              platform_notes: [],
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
      expect(screen.getByText(/No Verified Incidents Yet/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Skip to main content/i)).toBeInTheDocument();
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    // Toggle to light theme
    fireEvent.click(screen.getByRole("button", { name: /Switch to light theme/i }));
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");

    // Keyboard Escape closes mobile drawer
    fireEvent.click(screen.getByRole("button", { name: /Open navigation/i }));
    expect(screen.getByRole("dialog", { name: /Mobile navigation/i })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: /Mobile navigation/i })).not.toBeInTheDocument();
  });

  it("opens ConfirmDialog on destructive camera removal and executes only after confirm", async () => {
    const cams = [
      {
        id: 2,
        camera_id: "cam-dock",
        name: "Loading Dock",
        location: "Dock B",
        source_type: "synthetic_test",
        device_index: 0,
        browser_device_id: null,
        enabled: true,
        status: "idle",
        running: false,
        session_id: null,
        frames_processed: 0,
        fps: 0,
        uptime_seconds: 0,
        is_test_mode: false,
        last_error: null,
        open_incidents: 0,
        total_incidents: 0,
        created_at: "2026-12-29T06:30:00Z",
        updated_at: "2026-12-29T06:30:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/cameras/cam-dock") && init?.method === "DELETE") {
        return new Response(JSON.stringify({ deleted: true }), { status: 200 });
      }
      if (url.includes("/api/cameras/health")) {
        return new Response(
          JSON.stringify({
            total_cameras: cams.length,
            active_cameras: 0,
            degraded_cameras: 0,
            disabled_cameras: 0,
            cameras: cams,
            platform_notes: [],
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CamerasPage />);

    await waitFor(() => {
      expect(screen.getByText("Loading Dock")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Delete cam-dock/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    // Cancel via Escape should not trigger DELETE
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/api/cameras/cam-dock",
      expect.objectContaining({ method: "DELETE" })
    );

    // Reopen and confirm delete
    fireEvent.click(screen.getByRole("button", { name: /Delete cam-dock/i }));
    fireEvent.click(screen.getByRole("button", { name: /Delete Camera/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/cameras/cam-dock",
        expect.objectContaining({ method: "DELETE" })
      );
    });
  });
});
