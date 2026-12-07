import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { E911AddressType, E911ConfigResponse } from "../../types/wizard";
import { E911Step } from "./E911Step";

const mockAddressTypes: E911AddressType[] = [
  { code: "1", label: "Apartment" },
  { code: "2", label: "Suite" },
];

interface UseWizardE911Mock {
  addressTypes: E911AddressType[];
  isLoadingAddressTypes: boolean;
  addressTypesFailed: boolean;
  retryAddressTypes: ReturnType<typeof vi.fn>;
  configureE911: ReturnType<typeof vi.fn>;
  isConfiguring: boolean;
  configResult: E911ConfigResponse | undefined;
  configError: Error | null;
  configErrorMessage: string;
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
  await user.type(screen.getByLabelText("First name"), "John");
  await user.type(screen.getByLabelText("Last name"), "Doe");
  await user.type(screen.getByLabelText("Email"), "john@example.com");
  await user.type(screen.getByLabelText("Street number"), "123");
  await user.type(screen.getByLabelText("Street name"), "Main St");
  await user.type(screen.getByLabelText("City"), "Anytown");
  await user.type(screen.getByLabelText("State"), "CO");
  await user.type(screen.getByLabelText("ZIP"), "80202");
}

describe("E911Step", () => {
  beforeEach(() => {
    e911Mock = {
      addressTypes: mockAddressTypes,
      isLoadingAddressTypes: false,
      addressTypesFailed: false,
      retryAddressTypes: vi.fn(),
      configureE911: vi.fn().mockResolvedValue(undefined),
      isConfiguring: false,
      configResult: undefined,
      configError: null,
      configErrorMessage: "",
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
    expect(screen.getByText("Where does this phone live?")).toBeInTheDocument();
    expect(
      screen.getByText("Cost: $1.50 to set up, then $1.50 a month."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Save address" }),
    ).toBeInTheDocument();
  });

  it("renders all address fields", () => {
    renderE911Step();
    expect(screen.getByLabelText("First name")).toBeInTheDocument();
    expect(screen.getByLabelText("Last name")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Street number")).toBeInTheDocument();
    expect(screen.getByLabelText("Street name")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Apartment, suite or unit"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("City")).toBeInTheDocument();
    expect(screen.getByLabelText("State")).toBeInTheDocument();
    expect(screen.getByLabelText("ZIP")).toBeInTheDocument();
  });

  it("asks for the kind of unit only when there is a unit", async () => {
    const user = userEvent.setup();
    renderE911Step();
    expect(screen.queryByLabelText("Kind of unit")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");

    expect(screen.getByLabelText("Kind of unit")).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Apartment" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Suite" })).toBeInTheDocument();
  });

  it("disables the kind of unit while the kinds are loading", async () => {
    const user = userEvent.setup();
    e911Mock.isLoadingAddressTypes = true;
    renderE911Step();
    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");
    expect(screen.getByLabelText("Kind of unit")).toBeDisabled();
  });

  it("files a house with no unit and no kind of unit", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    await user.click(screen.getByRole("button", { name: "Save address" }));

    expect(e911Mock.resetConfig).toHaveBeenCalled();
    expect(e911Mock.configureE911).toHaveBeenCalledWith({
      full_name: "John Doe",
      street_number: "123",
      street_name: "Main St",
      city: "Anytown",
      state: "CO",
      zip_code: "80202",
      email: "john@example.com",
      country: "US",
    });
  });

  it("submits the unit and the chosen kind of unit", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");
    await user.selectOptions(screen.getByLabelText("Kind of unit"), "2");
    await user.click(screen.getByRole("button", { name: "Save address" }));

    expect(e911Mock.configureE911).toHaveBeenCalledWith(
      expect.objectContaining({ address_number: "2B", address_type: "2" }),
    );
  });

  it("shows Saving… and disables submit while configuring", () => {
    e911Mock.isConfiguring = true;
    renderE911Step();
    const button = screen.getByRole("button", { name: "Saving…" });
    expect(button).toBeInTheDocument();
    expect(button).toBeDisabled();
  });

  it("renders the config error message", () => {
    e911Mock.configError = new Error("Invalid address");
    e911Mock.configErrorMessage = "Check the ZIP code.";
    renderE911Step();
    expect(screen.getByText("Check the ZIP code.")).toBeInTheDocument();
    expect(screen.queryByText(/\[\{/)).not.toBeInTheDocument();
  });

  it("says what is wrong with each field instead of sending it", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    const state = screen.getByLabelText("State");
    await user.clear(state);
    await user.type(state, "C1");
    const email = screen.getByLabelText("Email");
    await user.clear(email);
    await user.type(email, "a@b");
    await user.click(screen.getByRole("button", { name: "Save address" }));

    expect(e911Mock.configureE911).not.toHaveBeenCalled();
    expect(
      screen.getByText("Use the two-letter state, such as CO."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Enter an email address, such as name@example.com."),
    ).toBeInTheDocument();
  });

  it("sends trimmed values, so stray spaces are not a refusal", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    await user.type(screen.getByLabelText("ZIP"), " ");
    await user.type(screen.getByLabelText("City"), "  ");
    await user.click(screen.getByRole("button", { name: "Save address" }));

    expect(e911Mock.configureE911).toHaveBeenCalledWith(
      expect.objectContaining({ zip_code: "80202", city: "Anytown" }),
    );
  });

  it("asks for a kind of unit and preselects none", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await fillAddressForm(user);
    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");
    expect(screen.getByLabelText("Kind of unit")).toHaveValue("");
    await user.click(screen.getByRole("button", { name: "Save address" }));

    expect(e911Mock.configureE911).not.toHaveBeenCalled();
    expect(screen.getByText("Choose the kind of unit.")).toBeInTheDocument();
  });

  it("does not send a unit while the kinds of unit are loading", async () => {
    const user = userEvent.setup();
    e911Mock.isLoadingAddressTypes = true;
    renderE911Step();

    await fillAddressForm(user);
    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");

    expect(screen.getByRole("button", { name: "Save address" })).toBeDisabled();
  });

  it("says when the kinds of unit could not be loaded, with a retry", async () => {
    const user = userEvent.setup();
    e911Mock.addressTypesFailed = true;
    renderE911Step();

    await fillAddressForm(user);
    await user.type(screen.getByLabelText("Apartment, suite or unit"), "2B");
    expect(
      screen.getByText("We couldn't load the kinds of unit."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(e911Mock.retryAddressTypes).toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Save address" }));
    expect(e911Mock.configureE911).not.toHaveBeenCalled();
  });

  it("shows the configured success card with address summary", () => {
    e911Mock.configResult = {
      configured: true,
      did: "3035551234",
      address_summary: "123 Main St, Anytown, CO 80202",
    };
    renderE911Step();
    expect(screen.getByText("Your 911 address is saved")).toBeInTheDocument();
    expect(
      screen.getByText("123 Main St, Anytown, CO 80202"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save address" }),
    ).not.toBeInTheDocument();
  });

  it("reveals the skip warning when Skip 911 address is clicked", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip 911 address" }));

    expect(
      screen.getByText(
        "Without a 911 address, 911 will not work from this phone",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("I understand and accept the risk"),
    ).toBeInTheDocument();
  });

  it("keeps Skip E911 disabled until acknowledged", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip 911 address" }));

    const skipButton = screen.getByRole("button", { name: "Skip without 911" });
    expect(skipButton).toBeDisabled();

    await user.click(screen.getByLabelText("I understand and accept the risk"));
    expect(skipButton).toBeEnabled();
  });

  it("calls skipE911 once acknowledged and confirmed", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip 911 address" }));
    await user.click(screen.getByLabelText("I understand and accept the risk"));
    await user.click(screen.getByRole("button", { name: "Skip without 911" }));

    expect(e911Mock.skipE911).toHaveBeenCalled();
  });

  it("hides the warning and resets when Go Back is clicked", async () => {
    const user = userEvent.setup();
    renderE911Step();

    await user.click(screen.getByRole("button", { name: "Skip 911 address" }));
    await user.click(screen.getByRole("button", { name: "Go back" }));

    expect(
      screen.queryByText(
        "Without a 911 address, 911 will not work from this phone",
      ),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Skip 911 address" }),
    ).toBeInTheDocument();
  });
});
