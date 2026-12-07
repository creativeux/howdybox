import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthContext } from "./contexts/auth-context-value";
import { FamilyApp } from "./FamilyApp";
import { testAuth } from "./test/auth";
import { TestEditionProvider } from "./test/edition";

vi.mock("./contexts/PhoneContext", () => ({
  PhoneProvider: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("./hooks/useSelectedPhone", () => ({
  useSelectedPhone: () => ({
    dids: [{ did: "3035550142", description: "Kitchen rotary" }],
    isLoading: false,
    selectedDid: "3035550142",
    setSelectedDid: vi.fn(),
  }),
}));
vi.mock("./pages/Dashboard", () => ({ Dashboard: () => <p>Home screen</p> }));
vi.mock("./pages/CallLog", () => ({ CallLog: () => <p>Calls screen</p> }));
vi.mock("./pages/ParentalControls", () => ({
  ParentalControls: () => <p>Controls screen</p>,
}));
vi.mock("./pages/Family", () => ({ Family: () => <p>Family screen</p> }));
vi.mock("./pages/Diagnostic", () => ({
  Diagnostic: () => <p>Diagnostic screen</p>,
}));
vi.mock("./pages/SetupWizard", () => ({
  SetupWizard: ({
    externalProvisioningStep: Step,
  }: {
    externalProvisioningStep?: React.ComponentType;
  }) => <div>Setup screen{Step && <Step />}</div>,
}));

function renderApp(
  path: string,
  {
    tenancy = "dedicated",
    slots,
  }: {
    tenancy?: "dedicated" | "shared";
    slots?: Parameters<typeof FamilyApp>[0]["slots"];
  } = {},
) {
  render(
    <TestEditionProvider edition={{ provider_tenancy: tenancy }}>
      <MemoryRouter initialEntries={[path]}>
        <AuthContext.Provider value={testAuth()}>
          <FamilyApp slots={slots} />
        </AuthContext.Provider>
      </MemoryRouter>
    </TestEditionProvider>,
  );
}

describe("FamilyApp routes", () => {
  it.each([
    ["/", "Home screen"],
    ["/calls", "Calls screen"],
    ["/controls", "Controls screen"],
    ["/settings/family", "Family screen"],
    ["/settings/help/advanced", "Diagnostic screen"],
    ["/setup", "Setup screen"],
  ])("serves %s", (path, text) => {
    renderApp(path);
    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it.each([
    ["/diagnostic", "Diagnostic screen"],
    ["/family", "Family screen"],
    ["/no-such-page", "Home screen"],
  ])("redirects %s", (path, text) => {
    renderApp(path);
    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it("lists settings, with advanced troubleshooting, for a self-hosted household", async () => {
    renderApp("/settings");
    expect(
      screen.getByRole("heading", { level: 1, name: "Settings" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Family/ })).toHaveAttribute(
      "href",
      "/settings/family",
    );
    await userEvent.click(
      screen.getByRole("link", { name: /Advanced troubleshooting/ }),
    );
    expect(screen.getByText("Diagnostic screen")).toBeInTheDocument();
  });

  it("neither lists nor serves advanced troubleshooting on a shared provider account", () => {
    renderApp("/settings", { tenancy: "shared" });
    expect(
      screen.queryByRole("link", { name: /Advanced troubleshooting/ }),
    ).not.toBeInTheDocument();
  });

  it("sends a shared-tenancy visit to the diagnostic back to settings", () => {
    renderApp("/diagnostic", { tenancy: "shared" });
    expect(screen.queryByText("Diagnostic screen")).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Settings" }),
    ).toBeInTheDocument();
  });

  it("passes the account-step slot to the setup wizard", () => {
    renderApp("/setup", { slots: { accountStep: () => <p>Managed step</p> } });
    expect(screen.getByText("Managed step")).toBeInTheDocument();
  });
});
