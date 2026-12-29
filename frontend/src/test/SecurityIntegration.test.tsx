import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

describe("Commit 14 Comprehensive Frontend Security & Error Handling Integration", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.pushState({}, "", "/");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("clears expired token on 401 and redirects back to LoginPage", async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "expired-jwt-token");
    window.history.pushState({}, "", "/profiles");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me")) {
          return new Response(
            JSON.stringify({
              id: 1,
              username: "sec_user",
              display_name: "Sec User",
              role: "security_manager",
              is_active: true,
              created_at: "2026-12-29T12:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/profiles")) {
          return new Response(JSON.stringify({ detail: "Token has expired." }), {
            status: 401,
          });
        }
        if (url.includes("/api/auth/bootstrap-status")) {
          return new Response(JSON.stringify({ has_registered_users: true }), { status: 200 });
        }
        if (url.includes("/api/health")) {
          return new Response(JSON.stringify(mockHealth), { status: 200 });
        }
        if (url.includes("/api/system/capabilities")) {
          return new Response(JSON.stringify(mockCapabilities), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Username")).toBeInTheDocument();
    });
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBeNull();
  });

  it("displays login error banner cleanly on 401 invalid credentials", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/bootstrap-status")) {
          return new Response(JSON.stringify({ has_registered_users: true }), { status: 200 });
        }
        if (url.includes("/api/auth/login")) {
          return new Response(
            JSON.stringify({ detail: "Invalid username or password." }),
            { status: 401 }
          );
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Username")).toBeInTheDocument();
    });
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "baduser" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "WrongPassword!" } });
    fireEvent.click(screen.getByRole("button", { name: /^Sign In to Workspace$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Invalid username or password.");
    });
  });

  it("enforces ConfirmDialog before purging evidence snapshots and toggles consent on PrivacySettings", async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "mgr-token");
    window.history.pushState({}, "", "/settings");

    let consented = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/auth/me")) {
        return new Response(
          JSON.stringify({
            id: 2,
            username: "sec_mgr",
            display_name: "Security Manager",
            role: "security_manager",
            is_active: true,
            created_at: "2026-12-29T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/evidence/consents/incident_snapshots") && init?.method === "POST") {
        consented = true;
        return new Response(
          JSON.stringify({
            id: 1,
            purpose: "incident_snapshots",
            granted: true,
            scope_description: "Capture single incident snapshot on trigger",
            granted_at: "2026-12-29T12:00:00Z",
            revoked_at: null,
            updated_at: "2026-12-29T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/evidence/consents")) {
        return new Response(
          JSON.stringify([
            {
              id: 1,
              purpose: "incident_snapshots",
              granted: consented,
              scope_description: "Capture single incident snapshot on trigger",
              granted_at: null,
              revoked_at: null,
              updated_at: "2026-12-29T12:00:00Z",
            },
          ]),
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
      if (url.includes("/api/evidence/purge-expired") && init?.method === "POST") {
        return new Response(JSON.stringify({ purged: 3 }), { status: 200 });
      }
      if (url.includes("/api/audit/retention")) {
        return new Response(
          JSON.stringify({
            audit_log_retention_days: 90,
            incident_archive_days: 90,
            inactive_session_retention_days: 30,
            revoked_token_cleanup_enabled: true,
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
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("incident_snapshots")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Revoked \/ Off/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Consent Granted/i })).toBeInTheDocument();
    });

    // Confirmation dialog opens before purge
    fireEvent.click(screen.getByRole("button", { name: /Purge Expired Snapshots/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Purge Snapshots$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Purged 3 expired evidence file/i)).toBeInTheDocument();
    });
  });
});
