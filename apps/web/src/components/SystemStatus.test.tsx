import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SystemStatus } from "./SystemStatus";

afterEach(cleanup);

describe("SystemStatus", () => {
  it("renders each component exactly as reported", () => {
    render(
      <SystemStatus
        result={{
          kind: "report",
          report: {
            status: "degraded",
            version: "0.1.0",
            components: [
              { name: "postgres", status: "ok", detail: null },
              { name: "worker:geometry", status: "degraded", detail: "no live heartbeat" },
            ],
          },
        }}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("API 0.1.0: Degraded");
    expect(screen.getByText("worker:geometry: Degraded (no live heartbeat)")).toBeTruthy();
  });

  it("says plainly when the API is unreachable", () => {
    render(<SystemStatus result={{ kind: "unreachable", reason: "API is not reachable" }} />);
    expect(screen.getByRole("status").textContent).toBe("API is not reachable");
  });
});
