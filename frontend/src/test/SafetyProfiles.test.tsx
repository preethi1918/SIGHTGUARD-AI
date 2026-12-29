import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IntelligenceProfiles } from "../pages/IntelligenceProfiles";

describe("Commit 8 Configurable AI Safety Profiles", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders all 4 profiles, activates Healthcare Safety, and saves updated rules", async () => {
    const baseRules = {
      fall_detection_enabled: true,
      loitering_detection_enabled: true,
      restricted_zone_enabled: true,
      unusual_movement_enabled: true,
      restricted_zone_polygon: [[0.62, 0.15], [0.96, 0.15], [0.96, 0.92], [0.62, 0.92]],
      loitering_duration_seconds: 12,
      min_consecutive_frames: 3,
      event_confidence_threshold: 0.55,
      fall_confidence_threshold: 0.65,
      cooldown_seconds: 10,
      unusual_speed_threshold: 0.42,
    };
    const profiles = [
      {
        id: 1,
        slug: "workplace_safety",
        name: "Workplace Safety",
        description: "Workshop monitoring.",
        is_active: true,
        rules_json: baseRules,
        alert_rules_json: { min_severity: "LOW", sound_enabled: true, cooldown_seconds: 15 },
        updated_at: "2026-12-29T06:40:00Z",
      },
      {
        id: 2,
        slug: "campus_safety",
        name: "Campus Safety",
        description: "Campus perimeter monitoring.",
        is_active: false,
        rules_json: baseRules,
        alert_rules_json: { min_severity: "MEDIUM", sound_enabled: true, cooldown_seconds: 15 },
        updated_at: "2026-12-29T06:40:00Z",
      },
      {
        id: 3,
        slug: "healthcare_safety",
        name: "Healthcare Safety",
        description: "High-sensitivity fall candidate detection.",
        is_active: false,
        rules_json: { ...baseRules, fall_confidence_threshold: 0.55 },
        alert_rules_json: { min_severity: "LOW", sound_enabled: true, cooldown_seconds: 10 },
        updated_at: "2026-12-29T06:40:00Z",
      },
      {
        id: 4,
        slug: "public_space_safety",
        name: "Public Space Safety",
        description: "Public zone anomaly monitoring.",
        is_active: false,
        rules_json: baseRules,
        alert_rules_json: { min_severity: "MEDIUM", sound_enabled: false, cooldown_seconds: 20 },
        updated_at: "2026-12-29T06:40:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/profiles/healthcare_safety/select")) {
        return new Response(JSON.stringify({ ...profiles[2], is_active: true }), { status: 200 });
      }
      if (url.includes("/api/profiles/workplace_safety") && init?.method === "PUT") {
        return new Response(JSON.stringify(profiles[0]), { status: 200 });
      }
      return new Response(JSON.stringify(profiles), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<IntelligenceProfiles />);

    await waitFor(() => {
      expect(screen.getByTestId("profile-card-workplace_safety")).toBeInTheDocument();
    });
    expect(screen.getByTestId("profile-card-campus_safety")).toBeInTheDocument();
    expect(screen.getByTestId("profile-card-healthcare_safety")).toBeInTheDocument();
    expect(screen.getByTestId("profile-card-public_space_safety")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Activate Healthcare Safety/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/profiles/healthcare_safety/select",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Save Profile Configuration/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/profiles/healthcare_safety",
        expect.objectContaining({ method: "PUT" })
      );
    });
  });
});
