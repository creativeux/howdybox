import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ServerOption, SubAccountResponse } from "../../types/wizard";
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

function renderSubAccountStep() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <SubAccountStep />
      </MemoryRouter>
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
    expect(screen.getByLabelText("Phone Name (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("POP Server")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create Phone Account" }),
    ).toBeInTheDocument();
  });

  it("renders all server options with the recommended marker", () => {
    renderSubAccountStep();
    expect(
      screen.getByRole("option", {
        name: "Atlanta (atlanta1.voip.ms) — Recommended",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Seattle (seattle1.voip.ms)" }),
    ).toBeInTheDocument();
  });

  it("defaults the select to the default server", () => {
    renderSubAccountStep();
    const select = screen.getByLabelText("POP Server") as HTMLSelectElement;
    expect(select.value).toBe("atlanta1.voip.ms");
  });

  it("disables the POP server select while servers are loading", () => {
    subAccountMock.isLoadingServers = true;
    renderSubAccountStep();
    expect(screen.getByLabelText("POP Server")).toBeDisabled();
  });

  it("creates a sub-account with the entered name and selected server", async () => {
    const user = userEvent.setup();
    renderSubAccountStep();

    await user.type(
      screen.getByLabelText("Phone Name (optional)"),
      "kids-phone",
    );
    await user.selectOptions(
      screen.getByLabelText("POP Server"),
      "seattle1.voip.ms",
    );
    await user.click(
      screen.getByRole("button", { name: "Create Phone Account" }),
    );

    expect(subAccountMock.resetCreate).toHaveBeenCalled();
    expect(subAccountMock.createSubAccount).toHaveBeenCalledWith({
      username: "kids-phone",
      popServer: "seattle1.voip.ms",
    });
  });

  it("passes undefined name when phone name left blank", async () => {
    const user = userEvent.setup();
    renderSubAccountStep();

    await user.click(
      screen.getByRole("button", { name: "Create Phone Account" }),
    );

    expect(subAccountMock.createSubAccount).toHaveBeenCalledWith({
      username: undefined,
      popServer: "atlanta1.voip.ms",
    });
  });

  it("shows Creating... and disables the button while creating", () => {
    subAccountMock.isCreating = true;
    renderSubAccountStep();
    const button = screen.getByRole("button", { name: "Creating..." });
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

    expect(screen.getByText("Phone Account Created")).toBeInTheDocument();
    expect(screen.getByText("SIP Username")).toBeInTheDocument();
    expect(screen.getAllByText("100000_kids").length).toBeGreaterThan(0);
    expect(screen.getByText("s3cr3tpass")).toBeInTheDocument();
    expect(screen.getByText("POP Server")).toBeInTheDocument();
    expect(screen.getByText(/Save this password/)).toBeInTheDocument();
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
      screen.queryByRole("button", { name: "Create Phone Account" }),
    ).not.toBeInTheDocument();
  });
});
