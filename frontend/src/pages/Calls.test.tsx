import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp, stubApi } from "../test/app";
import { Calls } from "./Calls";

const CONTROLS = {
  did: "3035550142",
  enabled: true,
  lock_international: true,
  voicemail_id: "",
  after_hours_action: "voicemail",
  allow_all_callers: false,
  timezone: "America/Denver",
  contacts: [],
  schedules: [],
};

function call(id: string, overrides: Record<string, unknown> = {}) {
  return {
    id,
    date: new Date().toISOString(),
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

const daysAgo = (n: number) =>
  new Date(Date.now() - n * 86_400_000).toISOString();

function stubCalls(calls: unknown[] | { status: number }) {
  return stubApi({
    "/controls": CONTROLS,
    "/api/calls": Array.isArray(calls)
      ? { calls, total: calls.length, stats: {} }
      : calls,
  });
}

const callUrls = (fetchMock: ReturnType<typeof stubApi>) =>
  fetchMock.mock.calls
    .map(([url]) => String(url))
    .filter((url) => url.includes("/api/calls"));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Calls", () => {
  it("groups calls by day and words each one", async () => {
    stubCalls([
      call("a"),
      call("b", {
        direction: "outgoing",
        contact_name: null,
        phone_number: "3035550190",
        duration_seconds: 0,
        disposition: "missed",
      }),
      call("c", {
        date: daysAgo(1),
        disposition: "missed",
        duration_seconds: 0,
      }),
    ]);
    renderApp(<Calls />);

    expect(
      await screen.findByRole("heading", { level: 2, name: "Today" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Yesterday" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Incoming · answered")).toBeInTheDocument();
    expect(screen.getByText("18 min")).toBeInTheDocument();
    expect(screen.getByText("(303) 555-0190")).toBeInTheDocument();
    expect(screen.getByText("Outgoing · no answer")).toBeInTheDocument();
    expect(screen.getByText("Incoming · missed")).toBeInTheDocument();
  });

  it("asks for the selected phone's last seven days by default", async () => {
    const fetchMock = stubCalls([call("a")]);
    renderApp(<Calls />);
    await screen.findByText("Incoming · answered");

    const url = new URL(callUrls(fetchMock)[0], "http://localhost");
    expect(url.searchParams.get("did")).toBe("3035550142");
    expect(url.searchParams.get("disposition")).toBeNull();
    // Seven days back to today where the phone is, plus a day on each side
    // because the call log is asked for by UTC day.
    const from = new Date(url.searchParams.get("date_from")!);
    const to = new Date(url.searchParams.get("date_to")!);
    expect(Math.round((to.getTime() - from.getTime()) / 86_400_000)).toBe(9);
  });

  describe("days are days where the phone is", () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    it("counts today from the phone's clock, not UTC", async () => {
      // 6:30 PM on Dec 1 in Denver is already Dec 2 in UTC.
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-02T01:30:00Z"));
      const fetchMock = stubCalls([
        call("a", { date: "2026-12-02T01:00:00Z" }),
      ]);
      renderApp(<Calls />);
      await screen.findByText("Incoming · answered");

      const url = new URL(callUrls(fetchMock)[0], "http://localhost");
      // Nov 24 to Dec 1 in Denver, widened by a day each way.
      expect(url.searchParams.get("date_from")).toBe("2026-11-23");
      expect(url.searchParams.get("date_to")).toBe("2026-12-02");

      await userEvent.click(
        screen.getByRole("button", { name: "Last 7 days" }),
      );
      await userEvent.click(
        screen.getByRole("option", { name: "Choose dates" }),
      );
      expect(screen.getByLabelText("To")).toHaveValue("2026-12-01");
      expect(screen.getByLabelText("From")).toHaveValue("2026-11-24");
    });

    it("shows exactly the chosen local day", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-05T18:00:00Z"));
      // Denver is UTC-7: Dec 1 there runs 07:00Z Dec 1 to 07:00Z Dec 2.
      const fetchMock = stubCalls([
        call("next-day", {
          date: "2026-12-02T07:00:00Z",
          contact_name: "Next day",
        }),
        call("late", { date: "2026-12-02T06:59:00Z", contact_name: "Late" }),
        call("early", { date: "2026-12-01T07:00:00Z", contact_name: "Early" }),
        call("before", {
          date: "2026-12-01T00:30:00Z",
          contact_name: "Evening before",
        }),
      ]);
      renderApp(<Calls />);
      await screen.findByText("Late");

      await userEvent.click(
        screen.getByRole("button", { name: "Last 7 days" }),
      );
      await userEvent.click(
        screen.getByRole("option", { name: "Choose dates" }),
      );
      fireEvent.change(screen.getByLabelText("To"), {
        target: { value: "2026-12-01" },
      });
      fireEvent.change(screen.getByLabelText("From"), {
        target: { value: "2026-12-01" },
      });

      await vi.waitFor(() => {
        const last = new URL(callUrls(fetchMock).at(-1)!, "http://localhost");
        expect(last.searchParams.get("date_from")).toBe("2026-11-30");
        expect(last.searchParams.get("date_to")).toBe("2026-12-02");
      });
      await vi.waitFor(() => {
        expect(screen.getByText("Late")).toBeInTheDocument();
        expect(screen.queryByText("Next day")).not.toBeInTheDocument();
      });
      expect(screen.getByText("Early")).toBeInTheDocument();
      expect(screen.queryByText("Evening before")).not.toBeInTheDocument();
      // One heading: every call shown is on the day that was picked.
      expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
    });
  });

  it("filters to missed calls", async () => {
    const fetchMock = stubCalls([call("a")]);
    renderApp(<Calls />);
    await screen.findByText("Incoming · answered");

    await userEvent.click(screen.getByRole("radio", { name: "Missed" }));
    await vi.waitFor(() =>
      expect(
        callUrls(fetchMock).some((url) => url.includes("disposition=missed")),
      ).toBe(true),
    );
    expect(screen.getByRole("radio", { name: "Missed" })).toBeChecked();
  });

  it("filters to callers who were not on the list, and offers to add them", async () => {
    const fetchMock = stubCalls([
      call("n", {
        contact_name: null,
        phone_number: "3035550190",
        disposition: "missed",
        duration_seconds: 0,
        reason: "not_on_list",
        sent_to_voicemail: true,
      }),
    ]);
    renderApp(<Calls />);
    await userEvent.click(
      await screen.findByRole("radio", { name: "Not on the list" }),
    );
    await vi.waitFor(() =>
      expect(
        callUrls(fetchMock).some((url) => url.includes("reason=not_on_list")),
      ).toBe(true),
    );
    expect(
      screen.getByText("Incoming · not on the list, sent to voicemail"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Add to who can call" }),
    ).toHaveAttribute("href", "/controls?add=3035550190");
  });

  it("does not offer to add a caller who hid their number", async () => {
    stubCalls([
      call("n", {
        contact_name: null,
        phone_number: "anonymous",
        disposition: "missed",
        reason: "not_on_list",
      }),
      call("s", {
        contact_name: null,
        phone_number: "5550190",
        disposition: "missed",
        reason: "not_on_list",
      }),
    ]);
    renderApp(<Calls />);
    expect(await screen.findAllByText(/not on the list/)).not.toHaveLength(0);
    expect(
      screen.queryByRole("link", { name: "Add to who can call" }),
    ).not.toBeInTheDocument();
  });

  it("does not offer to add someone who is already a contact", async () => {
    stubCalls([
      call("n", {
        contact_name: "Grandma",
        disposition: "missed",
        reason: "not_on_list",
      }),
    ]);
    renderApp(<Calls />);
    await screen.findByText("Grandma");
    expect(
      screen.queryByRole("link", { name: "Add to who can call" }),
    ).not.toBeInTheDocument();
  });

  it("widens to thirty days, or to chosen dates", async () => {
    const fetchMock = stubCalls([call("a")]);
    renderApp(<Calls />);
    await screen.findByText("Incoming · answered");

    await userEvent.click(screen.getByRole("button", { name: "Last 7 days" }));
    await userEvent.click(screen.getByRole("option", { name: "Last 30 days" }));
    await vi.waitFor(() => {
      const last = new URL(callUrls(fetchMock).at(-1)!, "http://localhost");
      const from = new Date(last.searchParams.get("date_from")!);
      const to = new Date(last.searchParams.get("date_to")!);
      expect(Math.round((to.getTime() - from.getTime()) / 86_400_000)).toBe(32);
    });

    expect(screen.queryByLabelText("From")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Last 30 days" }));
    await userEvent.click(screen.getByRole("option", { name: "Choose dates" }));
    expect(screen.getByLabelText("From")).toBeInTheDocument();
    expect(screen.getByLabelText("To")).toBeInTheDocument();
  });

  it("shows calls a page at a time", async () => {
    stubCalls(Array.from({ length: 30 }, (_, i) => call(`c${i}`)));
    renderApp(<Calls />);

    expect(await screen.findAllByText("Incoming · answered")).toHaveLength(25);
    await userEvent.click(
      screen.getByRole("button", { name: "Show more calls" }),
    );
    expect(screen.getAllByText("Incoming · answered")).toHaveLength(30);
    expect(
      screen.queryByRole("button", { name: "Show more calls" }),
    ).not.toBeInTheDocument();
  });

  it("has a warm empty state before the first call", async () => {
    stubCalls([]);
    renderApp(<Calls />);
    expect(
      await screen.findByRole("heading", { name: "No calls yet" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/The bells are ready/)).toBeInTheDocument();
  });

  it("says nothing matches when a filter empties the list", async () => {
    stubCalls([]);
    renderApp(<Calls />);
    await screen.findByRole("heading", { name: "No calls yet" });
    await userEvent.click(screen.getByRole("radio", { name: "Missed" }));
    expect(
      await screen.findByRole("heading", { name: "No calls match" }),
    ).toBeInTheDocument();
  });

  it("explains a failed load and offers to try again", async () => {
    const fetchMock = stubCalls({ status: 500 });
    renderApp(<Calls />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("We couldn't load the calls.");
    const before = callUrls(fetchMock).length;
    await userEvent.click(
      within(alert).getByRole("button", { name: "Try again" }),
    );
    await vi.waitFor(() =>
      expect(callUrls(fetchMock).length).toBeGreaterThan(before),
    );
  });

  it("points to setup when there is no phone yet", async () => {
    stubCalls([]);
    renderApp(<Calls />, { phones: [] });
    expect(await screen.findByRole("link", { name: /setup/i })).toHaveAttribute(
      "href",
      "/setup",
    );
    expect(
      screen.queryByRole("heading", { level: 1, name: "Calls" }),
    ).not.toBeInTheDocument();
  });
});
