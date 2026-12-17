import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { testAuth } from "../test/auth";
import { TestEditionProvider } from "../test/edition";
import type { PhoneHealth } from "../utils/phoneHealth";
import { Settings } from "./Settings";

const READY: PhoneHealth = {
  kind: "ready",
  tone: "success",
  title: "Your phone is ready to use.",
};

const state = vi.hoisted(() => ({
  health: null as unknown,
  dids: [] as { did: string; description: string }[],
  members: undefined as unknown[] | undefined,
  invitations: [] as { status: string }[],
  incoming: [] as unknown[],
}));

vi.mock("../hooks/useAuth", () => ({ useAuth: () => testAuth() }));
vi.mock("../hooks/useSelectedPhone", () => ({
  useSelectedPhone: () => ({
    dids: state.dids,
    isLoading: false,
    selectedDid: state.dids[0]?.did,
    setSelectedDid: () => {},
  }),
}));
vi.mock("../hooks/usePhoneHealth", () => ({
  usePhoneHealth: () => ({ health: state.health }),
}));
vi.mock("../hooks/useAccount", () => ({
  useMembers: () => ({ data: state.members }),
  useInvitations: () => ({ data: state.invitations }),
  useIncomingInvitations: () => ({ data: state.incoming }),
}));

function renderSettings(tenancy: "dedicated" | "shared" = "dedicated") {
  render(
    <MemoryRouter>
      <TestEditionProvider edition={{ provider_tenancy: tenancy }}>
        <Settings />
      </TestEditionProvider>
    </MemoryRouter>,
  );
}

function row(name: RegExp) {
  return screen.getByRole("link", { name });
}

describe("Settings", () => {
  beforeEach(() => {
    state.health = READY;
    state.dids = [{ did: "3035550142", description: "Kitchen rotary" }];
    state.members = [{}, {}, {}];
    state.invitations = [{ status: "pending" }, { status: "cancelled" }];
    state.incoming = [];
  });

  it("lists the five sections, each leading to its own page", () => {
    renderSettings();
    expect(
      screen.getByRole("heading", { level: 1, name: "Settings" }),
    ).toBeInTheDocument();
    const links = screen.getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/settings/phone",
      "/settings/family",
      "/settings/account",
      "/settings/service",
      "/settings/help",
    ]);
  });

  it("summarises each section", () => {
    renderSettings();
    expect(row(/Your phone/)).toHaveTextContent(
      "Kitchen rotary, (303) 555-0142",
    );
    expect(row(/Family/)).toHaveTextContent("3 members, 1 invitation pending");
    expect(row(/Your account/)).toHaveTextContent(
      "Sam Rivera, sam@example.com",
    );
    expect(row(/Phone service/)).toHaveTextContent("Your own carrier account");
    expect(row(/Help and troubleshooting/)).toHaveTextContent(
      "Everything looks fine",
    );
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
  });

  it("counts a single member with no pending invitations", () => {
    state.members = [{}];
    state.invitations = [];
    renderSettings();
    expect(row(/Family/)).toHaveTextContent("1 member");
    expect(row(/Family/)).not.toHaveTextContent("pending");
  });

  it("says so when there is no phone yet", () => {
    state.dids = [];
    renderSettings();
    expect(row(/Your phone/)).toHaveTextContent("No phone set up yet");
  });

  it("says the service is provided under shared tenancy", () => {
    renderSettings("shared");
    expect(row(/Phone service/)).toHaveTextContent("Provided for you");
    expect(row(/Phone service/)).not.toHaveTextContent(/carrier/i);
  });

  it("names the problem and flags Help when the phone needs attention", () => {
    state.health = {
      kind: "not_connected",
      tone: "danger",
      title: "The phone isn't connected.",
    } satisfies PhoneHealth;
    renderSettings();
    const help = row(/Help and troubleshooting/);
    expect(help).toHaveTextContent("The phone isn't connected.");
    expect(within(help).getByText("Needs attention")).toBeInTheDocument();
  });

  it("names a carrier outage without flagging it as the family's to fix", () => {
    state.health = {
      kind: "carrier_unreachable",
      tone: "external",
      title: "The phone carrier isn't answering right now.",
    } satisfies PhoneHealth;
    renderSettings();
    expect(row(/Help and troubleshooting/)).toHaveTextContent(
      "The phone carrier isn't answering right now.",
    );
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
  });

  it("flags Family when an invitation is waiting for you", () => {
    state.incoming = [{}];
    renderSettings();
    expect(within(row(/Family/)).getByText("Invitation")).toBeInTheDocument();
  });
});
