import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IncidentDetail } from "../pages/IncidentDetail";

describe("Commit 6 IncidentDetail & Evidence Reporting", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders incident timeline, saves resolution notes, resolves, and deletes evidence", async () => {
    const baseDetail = {
      id: 7,
      session_id: 2,
      event_id: 14,
      profile_slug: "workplace_safety",
      incident_type: "restricted_zone_breach",
      risk_level: "HIGH",
      status: "open",
      summary: "Subject entered restricted zone.",
      requires_verification: true,
      is_candidate: false,
      confidence: 0.92,
      camera_id: "browser_webcam:0",
      track_id: 1,
      consecutive_frames: 3,
      acknowledged_by: null,
      resolved_at: null,
      created_at: "2026-12-29T06:25:00Z",
      resolution_notes: null,
      timeline: [
        {
          id: 1,
          incident_id: 7,
          action: "incident_created",
          actor: "behaviour_engine",
          note: "Subject entered restricted zone.",
          created_at: "2026-12-29T06:25:00Z",
        },
      ],
      evidence_items: [
        {
          id: 3,
          incident_id: 7,
          mime_type: "image/jpeg",
          file_size_bytes: 2048,
          sha256_hash: "abcdef123456",
          purpose: "incident_snapshots",
          created_at: "2026-12-29T06:25:01Z",
        },
      ],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/incidents/7/notes")) {
        return new Response(
          JSON.stringify({ ...baseDetail, resolution_notes: "Checked area safely." }),
          { status: 200 }
        );
      }
      if (url.includes("/api/incidents/7/resolve")) {
        return new Response(
          JSON.stringify({
            ...baseDetail,
            status: "resolved",
            resolution_notes: "Checked area safely.",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/evidence/3") && init?.method === "DELETE") {
        return new Response(JSON.stringify({ deleted: true }), { status: 200 });
      }
      return new Response(JSON.stringify(baseDetail), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/incidents/7"]}>
        <Routes>
          <Route path="/incidents/:id" element={<IncidentDetail />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Incident #7/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/incident_created/i)).toBeInTheDocument();
    expect(screen.getByText(/Download PDF Report/i)).toHaveAttribute(
      "href",
      "/api/incidents/7/report.pdf"
    );

    fireEvent.change(screen.getByPlaceholderText(/Enter verification observations/i), {
      target: { value: "Checked area safely." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Notes/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/incidents/7/notes",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Delete Snapshot/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/evidence/3",
        expect.objectContaining({ method: "DELETE" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Resolve Incident/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/incidents/7/resolve",
        expect.objectContaining({ method: "POST" })
      );
    });
  });
});
