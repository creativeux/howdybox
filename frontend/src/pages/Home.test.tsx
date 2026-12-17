import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp, stubApi } from "../test/app";
import { Home } from "./Home";

const HEALTHY = {
  status: "ok",
  database: "connected",
  provider: "reachable",
  voipms: "reachable",
};

const CONNECTED = {
  sip_registrations: [{ status: "registered" }],
  did_routing: {
    did: "3035550142",
    routing_target: "sub",
    routing_mode: "direct",
    routes_to_sub_account: true,
  },
  checked_at: "2026-03-04T23:12:00Z",
};

const CONTROLS = {
  did: "3035550142",
  enabled: true,
  lock_international: true,
  voicemail_id: "",
  after_hours_action: "voicemail",
  allow_all_callers: false,
  timezone: "America/Denver",
  contacts: [
    {
      id: "1",
      phone_number: "3035550117",
      display_name: "Mom",
      emergency: true,
      created_at: "2026-01-01T00:00:00Z",
    },
    {
      id: "2",
      phone_number: "7205550164",
      display_name: "Grandma Jo",
      emergency: false,
      created_at: "2026-01-01T00:00:00Z",
    },
  ],
  schedules: [],
};

function call(id: string, overrides: Record<string, unknown> = {}) {
  return {
    id,
    date: "2026-03-04T23:12:00Z",
    direction: "incoming",
    phone_number: "7205550164",
    caller_id: "7205550164",
    contact_name: "Grandma Jo",
    disposition: "answered",
    duration_seconds: 18 * 60,
    duration_display: "18m 0s",
    ...overrides,
  };
}

const NO_CALLS = { calls: [], total: 0, stats: {} };

function stubHome(overrides: Record<string, unknown> = {}) {
  return stubApi({
    "/api/health": HEALTHY,
    "/api/diagnostics": CONNECTED,
    "/controls": CONTROLS,
    "/api/calls": NO_CALLS,
    "/api/balance": { current_balance: "25.00" },
    ...overrides,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Home", () => {
  it("says the phone is ready and shows the phone, not system internals", async () => {
    stubHome();
    renderApp(<Home />);

    expect(
      await screen.findByText("Your phone is ready to use."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Kitchen rotary" }),
    ).toBeInTheDocument();
    expect(screen.getByText("(303) 555-0142")).toBeInTheDocument();
    expect(screen.getByText("Rings at any hour")).toBeInTheDocument();

    for (const internal of [/database/i, /voip\.ms/i, /balance/i, /SIP/]) {
      expect(screen.queryByText(internal)).not.toBeInTheDocument();
    }
  });

  it("summarises the rules and links them to Controls", async () => {
    stubHome();
    renderApp(<Home />);

    await screen.findByText("2 people, 1 always rings");
    expect(screen.getByRole("link", { name: /Who can call/ })).toHaveAttribute(
      "href",
      "/controls",
    );
    expect(
      screen.getByRole("link", { name: /When it rings/ }),
    ).toHaveTextContent("At any hour");
  });

  it("lists at most five recent calls and links to the rest", async () => {
    stubHome({
      "/api/calls": {
        calls: ["a", "b", "c", "d", "e", "f"].map((id) => call(id)),
        total: 6,
        stats: {},
      },
    });
    renderApp(<Home />);

    expect(await screen.findAllByText("Incoming · answered")).toHaveLength(5);
    expect(screen.getAllByText("Grandma Jo")).toHaveLength(5);
    expect(screen.getAllByText("18 min")).toHaveLength(5);
    expect(screen.getByRole("link", { name: "See all calls" })).toHaveAttribute(
      "href",
      "/calls",
    );
  });

  it("asks for recent calls once, as days in the phone's timezone", async () => {
    const fetchMock = stubHome();
    renderApp(<Home />);
    await screen.findByText(/No calls yet/);

    const asked = fetchMock.mock.calls
      .map(([url]) => new URL(String(url), "http://localhost"))
      .filter((url) => url.pathname === "/api/calls");
    expect(asked).toHaveLength(1);
    expect(asked[0].searchParams.get("timezone")).toBe("America/Denver");
    expect(asked[0].searchParams.get("did")).toBe("3035550142");
  });

  describe("the first call", () => {
    const DAY = 86_400_000;
    const callRequests = (fetchMock: ReturnType<typeof stubHome>) =>
      fetchMock.mock.calls
        .map(([url]) => new URL(String(url), "http://localhost"))
        .filter((url) => url.pathname === "/api/calls");
    const phone = (activatedDaysAgo: number) => [
      {
        did: "3035550142",
        description: "Kitchen rotary",
        activated_at: new Date(
          Date.now() - activatedDaysAgo * DAY,
        ).toISOString(),
      },
    ];

    afterEach(() => window.localStorage.clear());

    it("is looked for since setup while setup is recent", async () => {
      const fetchMock = stubHome({
        "/api/calls": {
          calls: [
            call("a", { date: new Date(Date.now() - DAY).toISOString() }),
          ],
          total: 1,
          stats: {},
        },
      });
      const phones = phone(3);
      renderApp(<Home />, { phones });
      expect(
        await screen.findByText("The phone rang, and someone picked up."),
      ).toBeInTheDocument();

      const ranged = callRequests(fetchMock).filter((url) =>
        url.searchParams.has("date_from"),
      );
      expect(ranged).toHaveLength(1);
      expect(ranged[0].searchParams.get("date_from")).toBe(
        phones[0].activated_at.slice(0, 10),
      );
    });

    it("is not looked for on a phone set up long ago, so its whole history is never asked for", async () => {
      const fetchMock = stubHome();
      renderApp(<Home />, { phones: phone(200) });
      await screen.findByText(/No calls yet/);

      // Only the recent calls are asked for: no request reaches back to setup.
      const requests = callRequests(fetchMock);
      expect(requests).toHaveLength(1);
      expect(requests[0].searchParams.has("date_from")).toBe(false);
    });
  });

  it("still warns that nobody always rings through when the phone could not be checked, and says it could not", async () => {
    stubHome({
      "/api/diagnostics": { status: 502 },
      "/controls": {
        ...CONTROLS,
        contacts: [CONTROLS.contacts[1]],
        schedules: [
          {
            schedule_type: "weekday",
            active_start: "00:00",
            active_end: "23:59",
          },
        ],
      },
    });
    renderApp(<Home />);
    const status = (
      await screen.findByText("No one is set to always ring through.")
    ).closest("[role=status]") as HTMLElement;
    expect(status).toHaveTextContent(
      "We couldn't check the phone itself just now.",
    );
    expect(status).not.toHaveTextContent(/calls work/i);
    expect(
      screen.getByRole("link", { name: "Add an emergency contact" }),
    ).toBeInTheDocument();
  });

  it("still mentions a low balance when the phone could not be checked", async () => {
    stubHome({
      "/api/diagnostics": { status: 502 },
      "/api/balance": { current_balance: "4.12" },
    });
    renderApp(<Home />);
    const status = (
      await screen.findByText("Your phone carrier balance is running low.")
    ).closest("[role=status]") as HTMLElement;
    expect(status).toHaveTextContent(
      "Calls stop when the balance reaches zero. We couldn't check the phone itself just now.",
    );
  });

  it("says so when there are no calls yet", async () => {
    stubHome();
    renderApp(<Home />);
    expect(await screen.findByText(/No calls yet/)).toBeInTheDocument();
  });

  it("raises an alert with what still works and one fix when the phone is not connected", async () => {
    stubHome({
      "/api/diagnostics": {
        ...CONNECTED,
        sip_registrations: [{ status: "not_registered" }],
      },
    });
    renderApp(<Home />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The phone isn't connected.");
    expect(alert).toHaveTextContent("including 911");
    expect(alert).toHaveTextContent("call history are safe");
    const links = within(alert).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveTextContent("See how to fix it");
    expect(links[0]).toHaveAttribute("href", "/settings/help");
    expect(
      screen.getByText("Not ringing until the phone is connected"),
    ).toBeInTheDocument();
  });

  it("warns when calls have no route to the phone", async () => {
    stubHome({
      "/api/diagnostics": {
        ...CONNECTED,
        did_routing: { ...CONNECTED.did_routing, routing_mode: "unreachable" },
      },
    });
    renderApp(<Home />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Calls aren't getting through to the phone.",
    );
  });

  it("warns when hours are set and nobody always rings through", async () => {
    stubHome({
      "/controls": {
        ...CONTROLS,
        contacts: [CONTROLS.contacts[1]],
        schedules: [
          {
            schedule_type: "weekday",
            active_start: "00:00",
            active_end: "23:59",
          },
          {
            schedule_type: "weekend",
            active_start: "00:00",
            active_end: "23:59",
          },
        ],
      },
    });
    renderApp(<Home />);
    expect(
      await screen.findByText("No one is set to always ring through."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Add an emergency contact" }),
    ).toHaveAttribute("href", "/controls");
  });

  it("mentions a low carrier balance to a self-hosted household", async () => {
    stubHome({ "/api/balance": { current_balance: "4.12" } });
    renderApp(<Home />);
    expect(
      await screen.findByText("Your phone carrier balance is running low."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open Phone service" }),
    ).toHaveAttribute("href", "/settings/service");
  });

  it("never asks for or mentions the balance on a shared carrier account", async () => {
    const fetchMock = stubHome({ "/api/balance": { current_balance: "0.00" } });
    renderApp(<Home />, { edition: { provider_tenancy: "shared" } });

    expect(
      await screen.findByText("Your phone is ready to use."),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/balance"),
      ),
    ).toBe(false);
  });

  it("explains a carrier outage without blaming the family", async () => {
    stubHome({
      "/api/health": { ...HEALTHY, provider: "unavailable" },
      "/api/diagnostics": { status: 502 },
    });
    renderApp(<Home />);
    const status = await screen.findByText(
      "The phone carrier isn't answering right now.",
    );
    expect(status.closest("[role=status]")).toHaveTextContent(
      "you did nothing wrong.",
    );
  });

  it("keeps the phone's status while the carrier is only slow", async () => {
    stubHome({ "/api/health": { ...HEALTHY, provider: "unavailable" } });
    renderApp(<Home />);
    expect(
      await screen.findByText("Your phone is ready to use."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/isn't answering/)).not.toBeInTheDocument();
  });

  it("offers to try again when the app cannot reach its server", async () => {
    const fetchMock = stubHome({ "/api/health": { status: 500 } });
    renderApp(<Home />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("We can't check on your phone right now.");
    const before = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes("/api/health"),
    ).length;
    await userEvent.click(
      within(alert).getByRole("button", { name: "Try again" }),
    );
    const after = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes("/api/health"),
    ).length;
    expect(after).toBeGreaterThan(before);
  });

  it("treats controls that were never turned on as no rules", async () => {
    stubHome({ "/controls": { status: 404 } });
    renderApp(<Home />);
    expect(
      await screen.findByText("Your phone is ready to use."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Who can call/ }),
    ).toHaveTextContent("Anyone");
  });

  describe("when the phone could not be checked", () => {
    const count = (fetchMock: ReturnType<typeof stubHome>, path: string) =>
      fetchMock.mock.calls.filter(([url]) => String(url).includes(path)).length;

    it.each([
      ["the check fails", { status: 502 }],
      [
        "the adapter's state comes back unknown",
        { ...CONNECTED, sip_registrations: [{ status: "unknown" }] },
      ],
      [
        "no adapter is reported at all",
        { ...CONNECTED, sip_registrations: [] },
      ],
      ["the route for calls is missing", { ...CONNECTED, did_routing: null }],
    ])("does not say the phone is ready when %s", async (_label, reply) => {
      stubHome({ "/api/diagnostics": reply });
      renderApp(<Home />);

      const status = (
        await screen.findByText("We couldn't check your phone just now.")
      ).closest("[role=status]");
      expect(status).not.toBeNull();
      expect(screen.queryByText(/Your phone is ready/)).not.toBeInTheDocument();
      // Calm: a status, not an alert.
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    it("checks again on Try again", async () => {
      const fetchMock = stubHome({ "/api/diagnostics": { status: 502 } });
      renderApp(<Home />);
      await screen.findByText("We couldn't check your phone just now.");

      const before = count(fetchMock, "/api/diagnostics");
      await userEvent.click(screen.getByRole("button", { name: "Try again" }));
      await vi.waitFor(() =>
        expect(count(fetchMock, "/api/diagnostics")).toBeGreaterThan(before),
      );
    });

    it("says the rules could not be loaded, not that there are none", async () => {
      const fetchMock = stubHome({ "/controls": { status: 500 } });
      renderApp(<Home />);

      expect(
        await screen.findByText("We couldn't load your rules just now."),
      ).toBeInTheDocument();
      expect(screen.queryByText("Anyone")).not.toBeInTheDocument();
      expect(screen.queryByText("At any hour")).not.toBeInTheDocument();
      expect(screen.queryByText("Rings at any hour")).not.toBeInTheDocument();
      expect(
        screen.getByText("We couldn't check the hours just now"),
      ).toBeInTheDocument();
      expect(screen.queryByText(/Your phone is ready/)).not.toBeInTheDocument();

      const before = count(fetchMock, "/controls");
      const rules = screen
        .getByText("We couldn't load your rules just now.")
        .closest("[role=status]") as HTMLElement;
      await userEvent.click(
        within(rules).getByRole("button", { name: "Try again" }),
      );
      await vi.waitFor(() =>
        expect(count(fetchMock, "/controls")).toBeGreaterThan(before),
      );
    });
  });

  describe("before a phone is set up", () => {
    it("invites the household to start setup", async () => {
      stubHome({ "/wizard/status": { status: 404 } });
      renderApp(<Home />, {
        auth: {
          user: {
            id: "1",
            email: "sam@example.com",
            name: "Sam Rivera",
            avatar_url: "",
            role: "owner",
            has_provider_connection: false,
            has_voipms_credentials: false,
          },
        },
        phones: [],
      });

      expect(
        await screen.findByRole("heading", {
          level: 1,
          name: "Let's set up your phone",
        }),
      ).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Start setup" })).toHaveAttribute(
        "href",
        "/setup",
      );
      expect(screen.queryByText("Recent calls")).not.toBeInTheDocument();
    });

    it("keeps asking for setup while a bought number is not yet in service", async () => {
      stubHome({ "/wizard/status": { status: 404 } });
      renderApp(<Home />, {
        auth: {
          user: {
            id: "1",
            email: "sam@example.com",
            name: "Sam Rivera",
            avatar_url: "",
            role: "owner",
            has_provider_connection: true,
            has_voipms_credentials: true,
            setup_complete: false,
          },
        },
      });
      expect(
        await screen.findByRole("link", { name: "Start setup" }),
      ).toBeInTheDocument();
      expect(screen.queryByText("Recent calls")).not.toBeInTheDocument();
    });

    it("shows where setup stands when it is under way", async () => {
      stubHome({
        "/wizard/status": {
          session_id: "s",
          path: "full",
          current_step: "did_purchase",
          phone_id: null,
          step_data: {},
          account_connected: true,
          account_username: null,
          existing_phones: [],
        },
      });
      renderApp(<Home />, { phones: [] });

      expect(
        await screen.findByRole("heading", {
          level: 1,
          name: "Your phone is almost ready",
        }),
      ).toBeInTheDocument();
      expect(screen.getByText("Step 5 of 9")).toBeInTheDocument();
      expect(screen.getByText("Number")).toBeInTheDocument();
      expect(screen.getByText("Next: Adapter")).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Continue setup" }),
      ).toHaveAttribute("href", "/setup");
    });
  });
});
