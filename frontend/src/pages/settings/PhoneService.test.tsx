import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TestEditionProvider } from "../../test/edition";
import { PhoneService } from "./PhoneService";

const state = vi.hoisted(() => ({
  provider: "reachable" as string | undefined,
  balance: "25.00" as string | undefined,
  balanceError: false,
  balanceEnabled: [] as boolean[],
}));

vi.mock("../../hooks/useHealth", () => ({
  useHealth: () => ({
    data: state.provider ? { provider: state.provider } : undefined,
    isLoading: !state.provider,
  }),
}));
vi.mock("../../hooks/useBalance", () => ({
  useBalance: (enabled = true) => {
    state.balanceEnabled.push(enabled);
    return {
      data:
        enabled && state.balance !== undefined
          ? { current_balance: state.balance }
          : undefined,
      isError: state.balanceError,
    };
  },
}));

function renderService(
  tenancy: "dedicated" | "shared" = "dedicated",
  servicePanel?: () => React.JSX.Element,
) {
  render(
    <MemoryRouter>
      <TestEditionProvider edition={{ provider_tenancy: tenancy }}>
        <PhoneService servicePanel={servicePanel} />
      </TestEditionProvider>
    </MemoryRouter>,
  );
}

describe("PhoneService", () => {
  beforeEach(() => {
    state.provider = "reachable";
    state.balance = "25.00";
    state.balanceError = false;
    state.balanceEnabled = [];
  });

  it("has a heading and a way back to Settings", () => {
    renderService();
    expect(
      screen.getByRole("heading", { level: 1, name: "Phone service" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
  });

  describe("with your own carrier account", () => {
    it("shows the carrier, that it is connected, and the balance as money", () => {
      renderService();
      expect(screen.getByText("VoIP.ms")).toBeInTheDocument();
      expect(screen.getByText("Connected")).toBeInTheDocument();
      expect(screen.getByText("$25.00")).toBeInTheDocument();
      expect(screen.queryByText("Low")).not.toBeInTheDocument();
      expect(
        screen.getByText(
          "This is the only place your carrier balance is shown.",
        ),
      ).toBeInTheDocument();
    });

    it("says when the carrier can't be reached", () => {
      state.provider = "unreachable";
      renderService();
      expect(screen.getByText("Slow or unavailable")).toBeInTheDocument();
      expect(screen.queryByText("Connected")).not.toBeInTheDocument();
    });

    it("warns when the balance is low", () => {
      state.balance = "4.12";
      renderService();
      expect(screen.getByText("$4.12")).toBeInTheDocument();
      expect(screen.getByText("Low")).toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent(
        "Your phone carrier balance is running low.",
      );
    });

    it("raises an alert when the balance has run out", () => {
      state.balance = "0.00";
      renderService();
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Your phone carrier balance has run out.",
      );
      expect(screen.getByText("Empty")).toBeInTheDocument();
    });

    it("says so when the balance can't be loaded", () => {
      state.balance = undefined;
      state.balanceError = true;
      renderService();
      expect(
        screen.getByText("We couldn't load the balance just now."),
      ).toBeInTheDocument();
      expect(screen.queryByText("Low")).not.toBeInTheDocument();
    });
  });

  describe("when the service is provided", () => {
    it("says there is nothing to manage, with no carrier or balance", () => {
      renderService("shared");
      expect(
        screen.getByText(
          "Your phone service is provided for you. There is nothing to manage here.",
        ),
      ).toBeInTheDocument();
      expect(screen.queryByText("VoIP.ms")).not.toBeInTheDocument();
      expect(screen.queryByText(/balance/i)).not.toBeInTheDocument();
      expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
    });

    it("never asks for the balance", () => {
      renderService("shared");
      expect(state.balanceEnabled).not.toContain(true);
    });

    it("renders the service panel in place of the default card", () => {
      renderService("shared", () => <p>Plan details</p>);
      expect(screen.getByText("Plan details")).toBeInTheDocument();
      expect(
        screen.queryByText(/There is nothing to manage here/),
      ).not.toBeInTheDocument();
    });
  });

  it("ignores the service panel for a household with its own carrier account", () => {
    renderService("dedicated", () => <p>Plan details</p>);
    expect(screen.queryByText("Plan details")).not.toBeInTheDocument();
    expect(screen.getByText("VoIP.ms")).toBeInTheDocument();
  });
});
