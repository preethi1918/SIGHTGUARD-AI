import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationCenter } from "../components/NotificationCenter";
import { EventHistory } from "../pages/EventHistory";

describe("Commit 5 NotificationCenter & EventHistory", () => {
  const sampleSettings = {
    enabled: true,
    browser_notifications_enabled: false,
    sound_enabled: true,
    min_severity: "LOW",
    cooldown_seconds: 15,
    muted_cameras_json: [],
    camera_routes_json: {},
    updated_at: "2026-12-29T06:20:00Z",
  };

  const sampleAlert = {
    id: 5,
    incident_id: 12,
    session_id: 2,
    camera_id: "browser_webcam:0",
    event_type: "fall_like_candidate",
    severity: "HIGH",
    title: "Fall Like Candidate",
    message: "Subject #1 fall-like motion across 3 frames.",
    confidence: 0.91,
    channels_json: ["in_app", "sound_chime"],
    status: "unread",
    acknowledged_by: null,
    acknowledged_at: null,
    resolved_at: null,
    created_at: "2026-12-29T06:20:00Z",
  };

  beforeEach(() => {
    vi.stubGlobal(
      "Notification",
      Object.assign(vi.fn(), {
        permission: "granted",
        requestPermission: vi.fn().mockResolvedValue("granted"),
      })
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("NotificationCenter shows unread badge, toggles settings, and acknowledges alerts", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/notifications/unread-count")) {
        return new Response(JSON.stringify({ unread_count: 1 }), { status: 200 });
      }
      if (url.includes("/api/notifications/settings") && init?.method === "PUT") {
        return new Response(JSON.stringify({ ...sampleSettings, sound_enabled: false }), {
          status: 200,
        });
      }
      if (url.includes("/api/notifications/settings")) {
        return new Response(JSON.stringify(sampleSettings), { status: 200 });
      }
      if (url.includes("/api/notifications/5/acknowledge")) {
        return new Response(JSON.stringify({ ...sampleAlert, status: "acknowledged" }), {
          status: 200,
        });
      }
      if (url.includes("/api/notifications")) {
        return new Response(JSON.stringify([sampleAlert]), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <NotificationCenter />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId("notification-unread-badge")).toHaveTextContent("1");
    });

    fireEvent.click(screen.getByTestId("notification-bell"));
    expect(screen.getByTestId("notification-drawer")).toBeInTheDocument();
    expect(screen.getByText(/Fall Like Candidate/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Toggle alert sound/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/notifications/settings",
        expect.objectContaining({ method: "PUT" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Acknowledge/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/notifications/5/acknowledge",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("EventHistory saves alert routing preferences and resolves notification", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/notifications/settings") && init?.method === "PUT") {
        return new Response(JSON.stringify({ ...sampleSettings, muted_cameras_json: ["cam:2"] }), {
          status: 200,
        });
      }
      if (url.includes("/api/notifications/settings")) {
        return new Response(JSON.stringify(sampleSettings), { status: 200 });
      }
      if (url.includes("/api/notifications/5/resolve")) {
        return new Response(JSON.stringify({ ...sampleAlert, status: "resolved" }), {
          status: 200,
        });
      }
      if (url.includes("/api/notifications")) {
        return new Response(JSON.stringify([sampleAlert]), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<EventHistory />);

    await waitFor(() => {
      expect(screen.getByText(/Fall Like Candidate/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Save Alert Settings/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/notifications/settings",
        expect.objectContaining({ method: "PUT" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Resolve/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/notifications/5/resolve",
        expect.objectContaining({ method: "POST" })
      );
    });
  });
});
