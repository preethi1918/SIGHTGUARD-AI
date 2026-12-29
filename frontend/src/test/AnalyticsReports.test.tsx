import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnalyticsReports } from "../pages/AnalyticsReports";

vi.mock("recharts", async () => {
  const actual = await vi.importActual<typeof import("recharts")>("recharts");
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 500, height: 250 }}>{children}</div>
    ),
  };
});

describe("Commit 9 AnalyticsReports", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders empty state when zero incidents and sessions exist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            start_date: null,
            end_date: null,
            total_incidents: 0,
            resolved_incidents: 0,
            pending_incidents: 0,
            acknowledged_incidents: 0,
            risk_distribution: [
              { risk_level: "HIGH", count: 0 },
              { risk_level: "MEDIUM", count: 0 },
              { risk_level: "LOW", count: 0 },
            ],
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
        )
      )
    );

    render(<AnalyticsReports />);
    await waitFor(() => {
      expect(screen.getByText(/No Recorded Monitoring Data Yet/i)).toBeInTheDocument();
    });
    expect(screen.getByTestId("kpi-total")).toHaveTextContent("0");
  });

  it("renders populated KPIs, filters by date range, and provides export links", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          start_date: null,
          end_date: null,
          total_incidents: 5,
          resolved_incidents: 3,
          pending_incidents: 2,
          acknowledged_incidents: 1,
          risk_distribution: [
            { risk_level: "HIGH", count: 2 },
            { risk_level: "MEDIUM", count: 2 },
            { risk_level: "LOW", count: 1 },
          ],
          trends_by_date: [{ date: "2026-12-29", total: 5, resolved: 3, high_risk: 2 }],
          camera_analytics: [
            { camera_id: "cam-primary", incidents: 5, open_incidents: 2, sessions: 2, frames: 240 },
          ],
          event_type_distribution: [{ event_type: "restricted_zone_breach", count: 5 }],
          monitoring_uptime_seconds: 125,
          total_sessions: 2,
          active_sessions: 0,
          total_frames_processed: 240,
          avg_stream_fps: 12.0,
          performance_metrics: {
            avg_inference_ms: 14.2,
            latest_inference_ms: 13.8,
            inference_fps: 70.4,
            frames_analyzed: 240,
            avg_detection_confidence: 0.87,
            model_loaded: true,
          },
        }),
        { status: 200 }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<AnalyticsReports />);
    await waitFor(() => {
      expect(screen.getByTestId("kpi-total")).toHaveTextContent("5");
    });
    expect(screen.getByTestId("kpi-resolved")).toHaveTextContent("3");
    expect(screen.getByTestId("kpi-pending")).toHaveTextContent("2");
    expect(screen.getByText("14.2 ms")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Start Date/i), { target: { value: "2026-12-29" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/analytics/overview?start_date=2026-12-29",
        expect.anything()
      );
    });
    expect(screen.getByText(/Export CSV/i)).toHaveAttribute(
      "href",
      "/api/analytics/report.csv?start_date=2026-12-29"
    );
  });
});
