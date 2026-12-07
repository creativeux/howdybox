import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PhoneHealthResult } from "../../hooks/usePhoneHealth";
import { TestEditionProvider } from "../../test/edition";
import { Help } from "./Help";

const recheck = vi.fn();

function healthy(): PhoneHealthResult {
  return {
    health: {
      kind: "ready",
      tone: "success",
      title: "Your phone is ready to use.",
    },
    ring: { kind: "ringing", until: 20 * 60 },
    controls: undefined,
    rules: "none",
    connected: true,
    callsUnreachable: false,
    checkedAt: "2026-12-03T23:31:00Z",
    isChecking: false,
    recheck,
  };
}

const state = vi.hoisted(() => ({
  result: null as unknown,
  hasPhone: true as boolean | undefined,
}));

vi.mock("../../hooks/usePhoneHealth", () => ({
  usePhoneHealth: () => state.result,
}));
vi.mock("../../hooks/useHasPhone", () => ({
  useHasPhone: () => state.hasPhone,
}));

function set(overrides: Partial<PhoneHealthResult>) {
  state.result = { ...healthy(), ...overrides };
}

function renderHelp(
  tenancy: "dedicated" | "shared" = "dedicated",
  supportPanel?: () => React.JSX.Element,
) {
  render(
    <MemoryRouter>
      <TestEditionProvider edition={{ provider_tenancy: tenancy }}>
        <Help supportPanel={supportPanel} />
      </TestEditionProvider>
    </MemoryRouter>,
  );
}

describe("Help", () => {
  beforeEach(() => {
    recheck.mockClear();
    state.hasPhone = true;
    set({});
  });

  it("has a heading and a way back to Settings", () => {
    renderHelp();
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "Help and troubleshooting",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
  });

  it("reports a working phone in plain words, with when it was checked", () => {
    renderHelp();
    expect(screen.getByText("The adapter is connected.")).toBeInTheDocument();
    expect(
      screen.getByText("Calls are reaching the phone."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The phone can ring right now."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("It's inside your set hours. Ringing until 8:00 PM."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Checked at/)).toHaveTextContent(
      /Checked at \d{1,2}:31 [AP]M/,
    );
    expect(
      screen.queryByRole("button", { name: "Check again" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/911 address/)).not.toBeInTheDocument();
  });

  it("gives a step to try and a recheck when the adapter isn't connected", async () => {
    set({ connected: false });
    renderHelp();
    expect(
      screen.getByText("The adapter isn't connected."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Try this:/)).toBeInTheDocument();
    expect(
      screen.getByText(/plugged into your router and its light is on/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("We can't tell yet if calls are reaching the phone."),
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(recheck).toHaveBeenCalledOnce();
  });

  it("can't tell about calls while the adapter's state is unknown", () => {
    set({ connected: null });
    renderHelp();
    expect(
      screen.getByText("We can't tell yet if the adapter is connected."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("We can't tell yet if calls are reaching the phone."),
    ).toBeInTheDocument();
  });

  it("does not say calls are reaching the phone when the route is not known", () => {
    set({ connected: true, callsUnreachable: null });
    renderHelp();
    expect(screen.getByText("The adapter is connected.")).toBeInTheDocument();
    expect(
      screen.getByText("We can't tell yet if calls are reaching the phone."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Calls are reaching the phone."),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/needs the adapter to be connected/),
    ).not.toBeInTheDocument();
  });

  it("does not say the phone can ring when the hours could not be loaded", () => {
    set({ ring: { kind: "unknown" }, rules: "failed" });
    renderHelp();
    expect(
      screen.getByText("We can't tell yet if the phone can ring right now."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("The phone can ring right now."),
    ).not.toBeInTheDocument();
  });

  it("names the day the quiet ends when it is not today", () => {
    set({
      ring: { kind: "quiet", until: 7 * 60, day: { ahead: 2, name: "Monday" } },
    });
    renderHelp();
    expect(
      screen.getByText(
        "It's outside your set hours. Quiet until Monday 7:00 AM.",
      ),
    ).toBeInTheDocument();
  });

  it("says when calls aren't getting through", () => {
    set({ callsUnreachable: true });
    renderHelp();
    expect(
      screen.getByText("Calls aren't getting through to the phone."),
    ).toBeInTheDocument();
  });

  it("says when the phone is quiet and until when", () => {
    set({ ring: { kind: "quiet", until: 7 * 60 } });
    renderHelp();
    expect(
      screen.getByText("The phone is quiet right now."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("It's outside your set hours. Quiet until 7:00 AM."),
    ).toBeInTheDocument();
  });

  it("says the phone rings at any hour when no hours are set", () => {
    set({ ring: { kind: "always" } });
    renderHelp();
    expect(
      screen.getByText("No hours are set, so it rings at any hour."),
    ).toBeInTheDocument();
  });

  it("offers to try again when the app's server can't be reached", async () => {
    set({
      health: {
        kind: "server_unreachable",
        tone: "danger",
        title: "We can't check on your phone right now.",
        detail: "Your phone should still work.",
      },
    });
    renderHelp();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We can't check on your phone right now.",
    );
    expect(
      screen.queryByText("The adapter is connected."),
    ).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(recheck).toHaveBeenCalledOnce();
  });

  it("points to setup when there is no phone to check", () => {
    state.hasPhone = false;
    set({ connected: null, checkedAt: undefined });
    renderHelp();
    expect(
      screen.getByText(/There is no phone to check yet/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Set up a phone" }),
    ).toHaveAttribute("href", "/setup");
  });

  it("leads a self-hosted household to Advanced", () => {
    renderHelp("dedicated", () => <p>Support details</p>);
    expect(screen.getByRole("link", { name: /Advanced/ })).toHaveAttribute(
      "href",
      "/settings/help/advanced",
    );
    expect(
      screen.getByText(/You run this HowdyBox yourself/),
    ).toBeInTheDocument();
    expect(screen.queryByText("Support details")).not.toBeInTheDocument();
  });

  it("points a provided-service household to whoever set it up, not to Advanced", () => {
    renderHelp("shared");
    expect(
      screen.queryByRole("link", { name: /Advanced/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Need a hand? Contact the people who set up your HowdyBox.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/has been told/)).not.toBeInTheDocument();
  });

  it("renders the support panel in place of the default card", () => {
    renderHelp("shared", () => <p>Support details</p>);
    expect(screen.getByText("Support details")).toBeInTheDocument();
    expect(screen.queryByText(/Need a hand/)).not.toBeInTheDocument();
  });
});
