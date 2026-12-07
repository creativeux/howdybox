import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp, stubApi } from "../test/app";
import { usePhoneHealth, type PhoneHealthOptions } from "./usePhoneHealth";

const ROUTES = {
  "/api/health": {
    status: "ok",
    database: "connected",
    provider: "reachable",
    voipms: "reachable",
  },
  "/api/diagnostics": {
    sip_registrations: [{ status: "registered" }],
    did_routing: {
      did: "3035550142",
      routing_target: "sub",
      routing_mode: "direct",
      routes_to_sub_account: true,
    },
    checked_at: "2026-03-04T23:12:00Z",
  },
  "/controls": { status: 404 },
  "/api/balance": { current_balance: "25.00" },
};

function Probe({ options }: { options?: PhoneHealthOptions }) {
  // With no options this is the call the shell makes.
  const { health } = usePhoneHealth(options);
  return <p>{health.title}</p>;
}

const asked = (fetchMock: ReturnType<typeof stubApi>, path: string) =>
  fetchMock.mock.calls.filter(([url]) => String(url).includes(path)).length;

const pass = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

describe("usePhoneHealth", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("checks once and then reads the last check, as the shell calls it", async () => {
    const fetchMock = stubApi(ROUTES);
    renderApp(<Probe />);
    await pass(10);
    expect(screen.getByText("Your phone is ready to use.")).toBeInTheDocument();
    expect(asked(fetchMock, "/api/diagnostics")).toBe(1);
    expect(asked(fetchMock, "/api/balance")).toBe(1);

    await pass(5 * 60_000);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(1);
    expect(asked(fetchMock, "/api/balance")).toBe(1);
  });

  it("keeps checking every minute where the screen asks for it", async () => {
    const fetchMock = stubApi(ROUTES);
    renderApp(<Probe options={{ live: true }} />);
    await pass(10);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(1);

    await pass(3 * 60_000);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(4);
    expect(asked(fetchMock, "/api/balance")).toBe(4);
  });

  it("lets the shell read what a live screen has just checked without asking again", async () => {
    const fetchMock = stubApi(ROUTES);
    renderApp(
      <>
        <Probe />
        <Probe options={{ live: true }} />
      </>,
    );
    await pass(10);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(1);
    await pass(60_000);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(2);
  });

  it("reports a failed check as not known, even after an earlier good one", async () => {
    const routes: Record<string, unknown> = { ...ROUTES };
    const fetchMock = stubApi(routes);
    renderApp(<Probe options={{ live: true }} />);
    await pass(10);
    expect(screen.getByText("Your phone is ready to use.")).toBeInTheDocument();

    routes["/api/diagnostics"] = { status: 502 };
    await pass(60_000);
    expect(asked(fetchMock, "/api/diagnostics")).toBe(2);
    expect(
      screen.getByText("We couldn't check your phone just now."),
    ).toBeInTheDocument();
  });
});
