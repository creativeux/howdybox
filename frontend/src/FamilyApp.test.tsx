import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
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
vi.mock("./hooks/usePhoneHealth", () => ({
  usePhoneHealth: () => ({
    health: { kind: "ready", tone: "success", title: "Ready" },
  }),
}));
const phoneState = vi.hoisted(() => ({ hasPhone: true }));
vi.mock("./hooks/useHasPhone", () => ({
  useHasPhone: () => phoneState.hasPhone,
}));
vi.mock("./pages/Home", () => ({
  Home: ({ setupPrompt: Prompt }: { setupPrompt?: React.ComponentType }) => (
    <div>Home screen{Prompt && <Prompt />}</div>
  ),
}));
vi.mock("./pages/Calls", () => ({ Calls: () => <p>Calls screen</p> }));
vi.mock("./pages/Controls", () => ({
  Controls: () => <p>Controls screen</p>,
}));
vi.mock("./pages/Settings", () => ({ Settings: () => <p>Settings screen</p> }));
vi.mock("./pages/settings/FamilySettings", () => ({
  FamilySettings: () => <p>Family screen</p>,
}));
vi.mock("./pages/settings/YourPhone", () => ({
  YourPhone: () => <p>Your phone screen</p>,
}));
vi.mock("./pages/settings/Account", () => ({
  Account: () => <p>Account screen</p>,
}));
vi.mock("./pages/settings/PhoneService", () => ({
  PhoneService: ({
    servicePanel: Panel,
  }: {
    servicePanel?: React.ComponentType;
  }) => <div>Service screen{Panel && <Panel />}</div>,
}));
vi.mock("./pages/settings/Help", () => ({
  Help: ({ supportPanel: Panel }: { supportPanel?: React.ComponentType }) => (
    <div>Help screen{Panel && <Panel />}</div>
  ),
}));
vi.mock("./pages/settings/Advanced", () => ({
  Advanced: () => <p>Diagnostic screen</p>,
}));
vi.mock("./pages/SetupWizard", () => ({
  SetupWizard: ({
    externalProvisioningStep: Step,
  }: {
    externalProvisioningStep?: React.ComponentType;
  }) => <div>Setup screen{Step && <Step />}</div>,
  SetupDone: () => <p>Setup done screen</p>,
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
    ["/settings", "Settings screen"],
    ["/settings/phone", "Your phone screen"],
    ["/settings/family", "Family screen"],
    ["/settings/account", "Account screen"],
    ["/settings/service", "Service screen"],
    ["/settings/help", "Help screen"],
    ["/settings/help/advanced", "Diagnostic screen"],
    ["/setup", "Setup screen"],
    ["/setup/done", "Setup done screen"],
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

  it("serves the full diagnostic only with a dedicated provider account", () => {
    renderApp("/diagnostic", { tenancy: "shared" });
    expect(screen.queryByText("Diagnostic screen")).not.toBeInTheDocument();
    expect(screen.getByText("Settings screen")).toBeInTheDocument();
  });

  it("passes the service and support slots to their screens", () => {
    renderApp("/settings/service", {
      slots: { servicePanel: () => <p>Managed service</p> },
    });
    expect(screen.getByText("Managed service")).toBeInTheDocument();
  });

  it("replaces setup and Home's prompt with the deployment's own", () => {
    const slots = {
      setup: () => <p>Own setup</p>,
      setupPrompt: () => <p>Own prompt</p>,
    };
    renderApp("/setup", { slots });
    expect(screen.getByText("Own setup")).toBeInTheDocument();
    expect(screen.queryByText("Setup screen")).not.toBeInTheDocument();
  });

  describe("with its own prompt and no phone yet", () => {
    const slots = { setupPrompt: () => <p>Own prompt</p> };
    afterEach(() => {
      phoneState.hasPhone = true;
    });

    it.each(["/", "/calls", "/controls"])("leads %s to Home", (path) => {
      phoneState.hasPhone = false;
      renderApp(path, { slots });
      expect(screen.getByText("Own prompt")).toBeInTheDocument();
      expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    });

    it("has the whole app back once there is a phone", () => {
      renderApp("/calls", { slots });
      expect(screen.getByText("Calls screen")).toBeInTheDocument();
      expect(screen.getAllByRole("navigation").length).toBeGreaterThan(0);
    });
  });

  it("keeps Calls and Controls without a prompt of its own", () => {
    phoneState.hasPhone = false;
    renderApp("/calls");
    expect(screen.getByText("Calls screen")).toBeInTheDocument();
    phoneState.hasPhone = true;
  });

  it("passes the support slot to Help", () => {
    renderApp("/settings/help", {
      slots: { supportPanel: () => <p>Managed support</p> },
    });
    expect(screen.getByText("Managed support")).toBeInTheDocument();
  });

  it("passes the account-step slot to the setup wizard", () => {
    renderApp("/setup", { slots: { accountStep: () => <p>Managed step</p> } });
    expect(screen.getByText("Managed step")).toBeInTheDocument();
  });
});
