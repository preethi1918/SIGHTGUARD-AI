import { render, screen, waitFor } from "@testing-library/react";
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
  timestamp: "2026-12-15T12:00:00Z",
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
  limitations: ["Test limitation"],
  available_profiles: [
    {
      id: 1,
      slug: "workplace_safety",
      name: "Smart Workplace & Laboratory Safety",
      tagline: "PPE checks, restricted zones, and fall-like candidate alerts",
      description: "Test profile",
      is_active: true,
      config_json: {},
      updated_at: "2026-12-15T12:00:00Z",
    },
  ],
};

describe("SIGHTGUARD AI Foundation", () => {
  beforeEach(() => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, "foundation-test-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        let body: unknown = [];
        if (url.includes("/api/auth/me")) {
          body = {
            id: 1,
            username: "foundation_admin",
            display_name: "Foundation Admin",
            role: "administrator",
            is_active: true,
            created_at: "2026-12-15T12:00:00Z",
          };
        } else if (url.includes("/api/health")) {
          body = mockHealth;
        } else if (url.includes("/api/system/capabilities")) {
          body = mockCapabilities;
        } else if (url.includes("/api/notifications/unread-count")) {
          body = { unread_count: 0 };
        }
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );
  });

  it("renders navigation sidebar and connects to backend health/capabilities", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/SIGHTGUARD AI Overview/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Backend & DB Ready")).toBeInTheDocument();
    expect(screen.getByText("Live Camera Monitoring")).toBeInTheDocument();
    expect(screen.getByText("Privacy & Settings")).toBeInTheDocument();
  });
});
