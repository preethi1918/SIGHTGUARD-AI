import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AUTH_TOKEN_STORAGE_KEY } from "../services/api";

const mockHealth = {
  status: "ok",
  app_name: "SIGHTGUARD AI",
  version: "1.0.0",
  environment: "test",
  database_connected: true,
  active_profile_slug: "workplace_safety",
  timestamp: "2026-12-29T12:00:00Z",
};

const mockCapabilities = {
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
};

describe("Authentication and Role-Based Access Control", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.pushState({}, "", "/");
  });

  it("redirects unauthenticated visitors to login and signs in successfully", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/auth/bootstrap-status")) {
        return new Response(JSON.stringify({ has_registered_users: true }), { status: 200 });
      }
      if (url.includes("/api/auth/login")) {
        return new Response(
          JSON.stringify({
            access_token: "jwt-token-op",
            token_type: "bearer",
            expires_at: "2026-12-29T13:00:00Z",
            user: {
              id: 2,
              username: "operator_one",
              display_name: "Operator One",
              role: "monitoring_operator",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
            },
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/health")) {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url.includes("/api/system/capabilities")) {
        return new Response(JSON.stringify(mockCapabilities), { status: 200 });
      }
      if (url.includes("/api/notifications/unread-count")) {
        return new Response(JSON.stringify({ unread_count: 0 }), { status: 200 });
      }
      if (url.includes("/api/notifications/settings")) {
        return new Response(
          JSON.stringify({
            enabled: true,
            browser_notifications_enabled: false,
            sound_enabled: false,
            min_severity: "LOW",
            cooldown_seconds: 15,
            muted_cameras_json: [],
            camera_routes_json: {},
            updated_at: "2026-12-29T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Username")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "operator_one" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "StrongPass!123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign In to Workspace$/i }));

    await waitFor(() => {
      expect(screen.getByText(/SIGHTGUARD AI Overview/i)).toBeInTheDocument();
    });
    expect(screen.getByText("operator_one")).toBeInTheDocument();
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBe("jwt-token-op");
  });

  it("blocks viewer access to operational routes and renders admin RBAC management on settings", async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "viewer-jwt");
    window.history.pushState({}, "", "/live");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me")) {
          return new Response(
            JSON.stringify({
              id: 4,
              username: "readonly_viewer",
              display_name: "Read Only Viewer",
              role: "viewer",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/health")) {
          return new Response(JSON.stringify(mockHealth), { status: 200 });
        }
        if (url.includes("/api/system/capabilities")) {
          return new Response(JSON.stringify(mockCapabilities), { status: 200 });
        }
        if (url.includes("/api/notifications/unread-count")) {
          return new Response(JSON.stringify({ unread_count: 0 }), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    const { unmount } = render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Access Restricted/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/does not have permission to operate this module/i)).toBeInTheDocument();
    unmount();

    // Verify Administrator access to /settings renders user role table
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "admin-jwt");
    window.history.pushState({}, "", "/settings");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me")) {
          return new Response(
            JSON.stringify({
              id: 1,
              username: "lead_admin",
              display_name: "Lead Admin",
              role: "administrator",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/auth/users")) {
          return new Response(
            JSON.stringify([
              {
                id: 1,
                username: "lead_admin",
                display_name: "Lead Admin",
                role: "administrator",
                is_active: true,
                created_at: "2026-12-29T12:00:00Z",
              },
              {
                id: 4,
                username: "readonly_viewer",
                display_name: "Read Only Viewer",
                role: "viewer",
                is_active: true,
                created_at: "2026-12-29T12:00:00Z",
              },
            ]),
            { status: 200 }
          );
        }
        if (url.includes("/api/evidence/consents")) {
          return new Response(JSON.stringify([]), { status: 200 });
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
          return new Response(JSON.stringify(mockHealth), { status: 200 });
        }
        if (url.includes("/api/system/capabilities")) {
          return new Response(JSON.stringify(mockCapabilities), { status: 200 });
        }
        if (url.includes("/api/notifications/unread-count")) {
          return new Response(JSON.stringify({ unread_count: 0 }), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Role-Based Access Control \(Administrator\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText("readonly_viewer")).toBeInTheDocument();
  });
});
