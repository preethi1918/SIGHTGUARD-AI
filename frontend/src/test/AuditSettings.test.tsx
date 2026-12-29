import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AUTH_TOKEN_STORAGE_KEY } from "../services/api";

describe("Commit 11 Audit Trail and Database Retention Controls", () => {
  beforeEach(() => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "admin-audit-token");
    window.history.pushState({}, "", "/settings");
  });

  it("displays audit trail, SQLite WAL stats, and triggers safe archival maintenance", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/auth/me")) {
        return new Response(
          JSON.stringify({
            id: 1,
            username: "audit_admin",
            display_name: "Audit Admin",
            role: "administrator",
            is_active: true,
            created_at: "2026-12-29T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/audit/maintenance") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            archived_incidents: 2,
            purged_revoked_tokens: 1,
            purged_audit_logs: 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/audit/logs")) {
        return new Response(
          JSON.stringify([
            {
              id: 10,
              category: "config",
              action: "safety_profile_selected",
              actor_user_id: 1,
              actor_username: "audit_admin",
              resource_type: "safety_profile",
              resource_id: "healthcare_safety",
              details_json: {},
              created_at: "2026-12-29T12:00:00Z",
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/audit/retention")) {
        return new Response(
          JSON.stringify({
            audit_log_retention_days: 90,
            incident_archive_days: 60,
            inactive_session_retention_days: 30,
            revoked_token_cleanup_enabled: true,
            updated_at: "2026-12-29T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/audit/stats")) {
        return new Response(
          JSON.stringify({
            journal_mode: "wal",
            database_size_bytes: 65536,
            active_indexes: ["ix_audit_logs_cat_created"],
            table_counts: { audit_logs: 1 },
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
      if (url.includes("/api/notifications/unread-count")) {
        return new Response(JSON.stringify({ unread_count: 0 }), { status: 200 });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Security & Configuration Audit Trail/i)).toBeInTheDocument();
    });
    expect(screen.getByText("safety_profile_selected")).toBeInTheDocument();
    expect(screen.getByText("wal")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run Safe Archival & Cleanup/i }));

    await waitFor(() => {
      expect(screen.getByText(/archived 2 resolved incident/i)).toBeInTheDocument();
    });
  });
});
