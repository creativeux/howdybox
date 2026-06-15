import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { E911AddressType, E911ConfigResponse } from "../../types/wizard";
import { E911Step } from "./E911Step";

const mockAddressTypes: E911AddressType[] = [
  { code: "1", label: "Residence" },
  { code: "2", label: "Business" },
];

interface UseWizardE911Mock {
  addressTypes: E911AddressType[];
  isLoadingAddressTypes: boolean;
  configureE911: ReturnType<typeof vi.fn>;
  isConfiguring: boolean;
  configResult: E911ConfigResponse | undefined;
  configError: Error | null;
  resetConfig: ReturnType<typeof vi.fn>;
  skipE911: ReturnType<typeof vi.fn>;
  isSkipping: boolean;
}

let e911Mock: UseWizardE911Mock;

vi.mock("../../hooks/useWizardE911", () => ({
  useWizardE911: () => e911Mock,
}));

function renderE911Step() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <E911Step />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function fillAddressForm(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("First Name"), "John");
  await user.type(screen.getByLabelText("Last Name"), "Doe");
  await user.type(screen.getByLabelText("Email"), "john@example.com");
  await user.type(screen.getByLabelText("Street #"), "123");
  await user.type(screen.getByLabelText("Street Name"), "Main St");
  await user.type(screen.getByLabelText("City"), "Anytown");
  await user.type(screen.getByLabelText("State"), "CO");
  await user.type(screen.getByLabelText("ZIP"), "80202");
}

describe("E911Step", () => {
  beforeEach(() => {
    e911Mock = {
      addressTypes: mockAddressTypes,
      isLoadingAddressTypes: false,
      configureE911: vi.fn().mockResolvedValue(undefined),
      isConfiguring: false,
      configResult: undefined,
      configError: null,
      resetConfig: vi.fn(),
      skipE911: vi.fn().mockResolvedValue(undefined),
      isSkipping: false,
    };
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the E911 form heading and cost notice", () => {
    renderE911Step();
    expect(screen.getByText("Emergency Services (E911)")).toBeInTheDocument();
    expect(
      screen.getByText("Cost: $1.50 setup + $1.50/month"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Set Up E911" }),
    ).toBeInTheDocument();
  });

  it("renders all address fields", () => {
    renderE911Step();
    expect(screen.getByLabelText("Address Type")).toBeInTheDocument();
    expect(screen.getByLabelText("First Name")).toBeInTheDocument();
    expect(screen.getByLabelText("Last Name")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Street #")).toBeInTheDocument();
    expect(screen.getByLabelText("Street Name")).toBeInTheDocument();
    expect(screen.getByLabelText("City")).toBeInTheDocument();
    expect(screen.getByLabelText("State")).toBeInTheDocument();
    expect(screen.getByLabelText("ZIP")).toBeInTheDocument();
  });

  it("renders address type options from the hook", () => {
    renderE911Step();
    expect(
      screen.getByRole("option", { name: "Residence" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Business" }),
    ).toBeInTheDocument();
  });

  it("disables the address type select while loading", () => {
    e911Mock.isLoadingAddressTypes = true;
    renderE911Step();
    expect(screen.getByLabelText("Address Type")).toBeDisabled();
  });

  it("submits the configured address with combined full name", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    await user.click(screen.getByRole("button", { name: "Set Up E911" }));

    expect(e911Mock.resetConfig).toHaveBeenCalled();
    expect(e911Mock.configureE911).toHaveBeenCalledWith({
      full_name: "John Doe",
      address_type: "1",
      street_number: "123",
      street_name: "Main St",
      city: "Anytown",
      state: "CO",
      zip_code: "80202",
      email: "john@example.com",
      country: "US",
    });
  });

  it("submits the selected address type", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.selectOptions(screen.getByLabelText("Address Type"), "2");
    await fillAddressForm(user);
    await user.click(screen.getByRole("button", { name: "Set Up E911" }));

    expect(e911Mock.configureE911).toHaveBeenCalledWith(
      expect.objectContaining({ address_type: "2" }),
    );
  });

  it("shows Configuring... and disables submit while configuring", () => {
    e911Mock.isConfiguring = true;
    renderE911Step();
    const button = screen.getByRole("button", { name: "Configuring..." });
    expect(button).toBeInTheDocument();
    expect(button).toBeDisabled();
  });

  it("renders the config error message", () => {
    e911Mock.configError = new Error("Invalid address");
    renderE911Step();
    expect(screen.getByText("Invalid address")).toBeInTheDocument();
  });

  it("shows the configured success card with address summary", () => {
    e911Mock.configResult = {
      configured: true,
      did: "3035551234",
      address_summary: "123 Main St, Anytown, CO 80202",
    };
    renderE911Step();
    expect(screen.getByText("E911 Configured")).toBeInTheDocument();
    expect(
      screen.getByText("123 Main St, Anytown, CO 80202"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Set Up E911" }),
    ).not.toBeInTheDocument();
  });

  it("reveals the skip warning when Skip E911 setup is clicked", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip E911 setup" }));

    expect(
      screen.getByText("Warning: No Emergency Services"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("I understand and accept the risk"),
    ).toBeInTheDocument();
  });

  it("keeps Skip E911 disabled until acknowledged", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip E911 setup" }));

    const skipButton = screen.getByRole("button", { name: "Skip E911" });
    expect(skipButton).toBeDisabled();

    await user.click(screen.getByLabelText("I understand and accept the risk"));
    expect(skipButton).toBeEnabled();
  });

  it("calls skipE911 once acknowledged and confirmed", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip E911 setup" }));
    await user.click(screen.getByLabelText("I understand and accept the risk"));
    await user.click(screen.getByRole("button", { name: "Skip E911" }));

    expect(e911Mock.skipE911).toHaveBeenCalled();
  });

  it("hides the warning and resets when Go Back is clicked", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip E911 setup" }));
    await user.click(screen.getByRole("button", { name: "Go Back" }));

    expect(
      screen.queryByText("Warning: No Emergency Services"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Skip E911 setup" }),
    ).toBeInTheDocument();
  });
});
