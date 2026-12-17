import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ServerOption, SubAccountResponse } from "../../types/wizard";
import { TestEditionProvider } from "../../test/edition";
import { SubAccountStep } from "./SubAccountStep";

const mockServers: ServerOption[] = [
  {
    hostname: "atlanta1.voip.ms",
    name: "Atlanta",
    pop: "atlanta",
    country: "US",
    recommended: true,
  },
  {
    hostname: "seattle1.voip.ms",
    name: "Seattle",
    pop: "seattle",
    country: "US",
    recommended: false,
  },
];

interface UseWizardSubAccountMock {
  servers: ServerOption[];
  defaultServer: string;
  isLoadingServers: boolean;
  createSubAccount: ReturnType<typeof vi.fn>;
  isCreating: boolean;
  subAccountResult: SubAccountResponse | undefined;
  createError: Error | null;
  resetCreate: ReturnType<typeof vi.fn>;
}

let subAccountMock: UseWizardSubAccountMock;

vi.mock("../../hooks/useWizardSubAccount", () => ({
  useWizardSubAccount: () => subAccountMock,
}));

function renderSubAccountStep(
  tenancy: "dedicated" | "shared" = "dedicated",
  lineCredentialsManaged = false,
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider
        edition={{
          provider_tenancy: tenancy,
          line_credentials_managed: lineCredentialsManaged,
        }}
      >
        <MemoryRouter>
          <SubAccountStep />
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("SubAccountStep", () => {
  beforeEach(() => {
    subAccountMock = {
      servers: mockServers,
      defaultServer: "atlanta1.voip.ms",
      isLoadingServers: false,
      createSubAccount: vi.fn().mockResolvedValue(undefined),
      isCreating: false,
      subAccountResult: undefined,
      createError: null,
      resetCreate: vi.fn(),
    };
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the phone name and POP server inputs", () => {
    renderSubAccountStep();
    expect(screen.getByLabelText("Phone name (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("Carrier server")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create phone line" }),
    ).toBeInTheDocument();
  });

  it("renders all server options with the recommended marker", () => {
    renderSubAccountStep();
    expect(
      screen.getByRole("option", {
        name: "Atlanta (atlanta1.voip.ms) (recommended)",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Seattle (seattle1.voip.ms)" }),
    ).toBeInTheDocument();
  });

  it("defaults the select to the default server", () => {
    renderSubAccountStep();
    const select = screen.getByLabelText("Carrier server") as HTMLSelectElement;
    expect(select.value).toBe("atlanta1.voip.ms");
  });

  it("disables the POP server select while servers are loading", () => {
    subAccountMock.isLoadingServers = true;
    renderSubAccountStep();
    expect(screen.getByLabelText("Carrier server")).toBeDisabled();
  });

  it("creates the line with the phone's name and selected server", async () => {
    const user = userEvent.setup();
    renderSubAccountStep();

    await user.type(
      screen.getByLabelText("Phone name (optional)"),
      "  Kids' phone ",
    );
    await user.selectOptions(
      screen.getByLabelText("Carrier server"),
      "seattle1.voip.ms",
    );
    await user.click(screen.getByRole("button", { name: "Create phone line" }));

    expect(subAccountMock.resetCreate).toHaveBeenCalled();
    expect(subAccountMock.createSubAccount).toHaveBeenCalledWith({
      friendlyName: "Kids' phone",
      popServer: "seattle1.voip.ms",
    });
  });

  it("sends no name when the phone's name is left blank", async () => {
    const user = userEvent.setup();
    renderSubAccountStep();

    await user.click(screen.getByRole("button", { name: "Create phone line" }));

    expect(subAccountMock.createSubAccount).toHaveBeenCalledWith({
      friendlyName: undefined,
      popServer: "atlanta1.voip.ms",
    });
  });

  it("shows Creating… and disables the button while creating", () => {
    subAccountMock.isCreating = true;
    renderSubAccountStep();
    const button = screen.getByRole("button", { name: "Creating…" });
    expect(button).toBeInTheDocument();
    expect(button).toBeDisabled();
  });

  it("renders the create error message", () => {
    subAccountMock.createError = new Error("Server unavailable");
    renderSubAccountStep();
    expect(screen.getByText("Server unavailable")).toBeInTheDocument();
  });

  it("shows the success card with SIP credentials after creation", () => {
    subAccountMock.subAccountResult = {
      sub_account_name: "100000_kids",
      sip_username: "100000_kids",
      sip_password: "s3cr3tpass",
      pop_server: "atlanta1.voip.ms",
    };
    renderSubAccountStep();

    expect(screen.getByText("Your phone line is ready")).toBeInTheDocument();
    expect(screen.getByText("Line username")).toBeInTheDocument();
    expect(screen.getAllByText("100000_kids").length).toBeGreaterThan(0);
    expect(screen.getByText("s3cr3tpass")).toBeInTheDocument();
    expect(screen.getByText("Carrier server")).toBeInTheDocument();
    expect(screen.getByText(/Save this password/)).toBeInTheDocument();
  });

  it("lists no credentials where the deployment manages them", () => {
    subAccountMock.subAccountResult = {
      sub_account_name: null,
      sip_username: null,
      sip_password: null,
      pop_server: null,
    };
    renderSubAccountStep("shared", true);
    expect(screen.getByText("Your phone line is ready")).toBeInTheDocument();
    expect(screen.queryByText(/Line (username|password)/)).toBeNull();
    expect(screen.queryByText(/Save this password/)).toBeNull();
  });

  it("does not render the form once a sub-account result exists", () => {
    subAccountMock.subAccountResult = {
      sub_account_name: "100000_kids",
      sip_username: "100000_kids",
      sip_password: "s3cr3tpass",
      pop_server: "atlanta1.voip.ms",
    };
    renderSubAccountStep();
    expect(
      screen.queryByRole("button", { name: "Create phone line" }),
    ).not.toBeInTheDocument();
  });

  describe("when the service is provided for the household", () => {
    const CARRIER = /voip\.ms|carrier server|atlanta1|seattle1/i;

    it("offers places by name only, never a server name", () => {
      const { container } = renderSubAccountStep("shared");
      expect(screen.queryByLabelText("Carrier server")).not.toBeInTheDocument();
      const select = screen.getByLabelText("Nearest city");
      expect(
        screen.getByRole("option", { name: "Atlanta (recommended)" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("option", { name: "Seattle" }),
      ).toBeInTheDocument();
      expect(select).toHaveDisplayValue("Atlanta (recommended)");
      // Not in the text, and not in the markup either.
      expect(container.innerHTML).not.toMatch(CARRIER);
    });

    it("still creates the line on the place that was picked", async () => {
      const user = userEvent.setup();
      renderSubAccountStep("shared");
      await user.selectOptions(
        screen.getByLabelText("Nearest city"),
        screen.getByRole("option", { name: "Seattle" }),
      );
      await user.click(
        screen.getByRole("button", { name: "Create phone line" }),
      );
      expect(subAccountMock.createSubAccount).toHaveBeenCalledWith({
        friendlyName: undefined,
        popServer: "seattle1.voip.ms",
      });
    });

    it("leaves the server out of the result", () => {
      subAccountMock.subAccountResult = {
        sub_account_name: "100000_kidsphone",
        sip_username: "100000_kidsphone",
        sip_password: "example-password",
        pop_server: "atlanta1.voip.ms",
      };
      const { container } = renderSubAccountStep("shared");
      expect(screen.getByText("Line username")).toBeInTheDocument();
      expect(screen.getByText("Line password")).toBeInTheDocument();
      expect(container.innerHTML).not.toMatch(CARRIER);
    });
  });

  describe("when the default server is not one of those on offer", () => {
    beforeEach(() => {
      subAccountMock.defaultServer = "dallas1.example.com";
    });

    it("sends the city it shows on a shared carrier account", async () => {
      renderSubAccountStep("shared");
      const city = screen.getByLabelText("Nearest city");
      expect(city).toHaveDisplayValue("Atlanta (recommended)");

      await userEvent.click(
        screen.getByRole("button", { name: "Create phone line" }),
      );
      expect(subAccountMock.createSubAccount).toHaveBeenCalledWith(
        expect.objectContaining({ popServer: "atlanta1.voip.ms" }),
      );
    });

    it("starts on the first city when none is recommended", async () => {
      subAccountMock.servers = mockServers
        .map((s) => ({ ...s, recommended: false }))
        .reverse();
      renderSubAccountStep("shared");
      expect(screen.getByLabelText("Nearest city")).toHaveDisplayValue(
        "Seattle",
      );
      await userEvent.click(
        screen.getByRole("button", { name: "Create phone line" }),
      );
      expect(subAccountMock.createSubAccount).toHaveBeenCalledWith(
        expect.objectContaining({ popServer: "seattle1.voip.ms" }),
      );
    });

    it("sends the server it shows on the household's own carrier account", async () => {
      renderSubAccountStep("dedicated");
      expect(screen.getByLabelText("Carrier server")).toHaveValue(
        "atlanta1.voip.ms",
      );
      await userEvent.click(
        screen.getByRole("button", { name: "Create phone line" }),
      );
      expect(subAccountMock.createSubAccount).toHaveBeenCalledWith(
        expect.objectContaining({ popServer: "atlanta1.voip.ms" }),
      );
    });

    it("still sends a city the parent picks", async () => {
      renderSubAccountStep("shared");
      await userEvent.selectOptions(
        screen.getByLabelText("Nearest city"),
        "Seattle",
      );
      await userEvent.click(
        screen.getByRole("button", { name: "Create phone line" }),
      );
      expect(subAccountMock.createSubAccount).toHaveBeenCalledWith(
        expect.objectContaining({ popServer: "seattle1.voip.ms" }),
      );
    });
  });
});
