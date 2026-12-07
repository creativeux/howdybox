import { ApiError } from "../../api/client";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { YourPhone } from "./YourPhone";

const setTimezone = vi.fn();

const state = vi.hoisted(() => ({
  dids: [] as {
    did: string;
    description: string;
    friendly_name?: string;
    e911_configured?: boolean | null;
  }[],
  renameError: false,
  phonesLoading: false,
  timezone: "America/Denver" as string | undefined,
  timezoneError: null as Error | null,
  wizard: null as { path: string; current_step: string } | null,
}));
vi.mock("../../hooks/useWizard", () => ({
  useWizard: () => ({ status: state.wizard }),
}));

vi.mock("../../hooks/useSelectedPhone", () => ({
  useSelectedPhone: () => ({
    dids: state.dids,
    isLoading: state.phonesLoading,
    selectedDid: state.dids[0]?.did,
    setSelectedDid: () => {},
  }),
}));
vi.mock("../../hooks/useParentalControls", () => ({
  useParentalControls: () => ({
    data: state.timezone ? { timezone: state.timezone } : undefined,
  }),
  useSetTimezone: (did: string) => ({
    setTimezone: (zone: string, options?: { onSuccess?: () => void }) =>
      setTimezone(did, zone, options),
    isPending: false,
    error: state.timezoneError,
    reset: () => {},
  }),
}));
const rename = vi.fn();
const e911 = vi.hoisted(() => ({
  data: undefined as
    | { configured: boolean; address: Record<string, string> | null }
    | undefined,
  isLoading: false,
  isFetching: false,
  isError: false,
  refetch: vi.fn(),
}));
vi.mock("../../hooks/useAuth", async () => {
  const { testAuth } = await import("../../test/auth");
  return { useAuth: () => testAuth() };
});
const saveAddress = vi.hoisted(() => ({
  mutate: vi.fn(),
  isPending: false,
  isError: false,
  error: null as Error | null,
  errorMessage: "",
  outcomeUnknown: false,
}));
vi.mock("../../hooks/usePhoneSettings", () => ({
  useE911Address: () => e911,
  useE911AddressTypes: () => ({
    data: {
      address_types: [
        { code: "1", label: "House" },
        { code: "2", label: "Apartment" },
      ],
    },
    isLoading: false,
  }),
  useSaveE911Address: () => saveAddress,
  useRenamePhone: (did: string) => ({
    rename: (name: string, options?: { onSuccess?: () => void }) =>
      rename(did, name, options),
    isPending: false,
    isError: state.renameError,
    reset: () => {},
  }),
}));
vi.mock("../../hooks/useAllowedContacts", () => ({
  useSupportedTimezones: () => ({
    data: [
      { id: "America/Denver", label: "Mountain Time" },
      { id: "America/Chicago", label: "Central Time" },
    ],
  }),
}));

const ADDRESS = {
  full_name: "Sam Rivera",
  street_number: "100",
  street_name: "Example St",
  address_number: "2B",
  address_type: "Apartment",
  city: "Denver",
  state: "CO",
  zip_code: "80202",
  country: "US",
};

function renderPhone() {
  render(
    <MemoryRouter>
      <YourPhone />
    </MemoryRouter>,
  );
}

describe("YourPhone", () => {
  beforeEach(() => {
    setTimezone.mockReset();
    rename.mockReset();
    e911.refetch.mockReset();
    saveAddress.mutate.mockReset();
    saveAddress.isError = false;
    saveAddress.error = null;
    saveAddress.errorMessage = "";
    saveAddress.outcomeUnknown = false;
    e911.isLoading = false;
    e911.isFetching = false;
    e911.isError = false;
    e911.data = { configured: true, address: ADDRESS };
    state.renameError = false;
    state.dids = [{ did: "3035550142", description: "Kitchen rotary" }];
    state.phonesLoading = false;
    state.wizard = null;
    state.timezone = "America/Denver";
    state.timezoneError = null;
  });

  it("shows the phone's name and number, with a way back to Settings", () => {
    renderPhone();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your phone" }),
    ).toBeInTheDocument();
    // Unnamed: the carrier's note is only a suggestion in the empty field.
    expect(screen.getByLabelText("Phone name")).toHaveValue("");
    expect(screen.getByPlaceholderText("Kitchen rotary")).toBeInTheDocument();
    expect(screen.getByText("(303) 555-0142")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Copy phone number" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
  });

  it("shows the timezone by its plain name", () => {
    renderPhone();
    expect(screen.getByText("Mountain Time")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("changes the timezone", async () => {
    setTimezone.mockImplementation(
      (_did: string, _zone: string, options?: { onSuccess?: () => void }) =>
        options?.onSuccess?.(),
    );
    renderPhone();
    await userEvent.click(
      screen.getByRole("button", { name: "Change timezone" }),
    );
    const select = screen.getByRole("combobox", { name: "Timezone" });
    expect(select).toHaveValue("America/Denver");
    await userEvent.selectOptions(select, "Central Time");

    expect(setTimezone).toHaveBeenCalledWith(
      "3035550142",
      "America/Chicago",
      expect.anything(),
    );
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("can back out of changing the timezone", async () => {
    renderPhone();
    await userEvent.click(
      screen.getByRole("button", { name: "Change timezone" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(setTimezone).not.toHaveBeenCalled();
  });

  it("says what to do when the timezone can't be changed", async () => {
    state.timezoneError = new Error("boom");
    renderPhone();
    await userEvent.click(
      screen.getByRole("button", { name: "Change timezone" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't change the timezone. Try again in a moment.",
    );
    expect(screen.queryByText("boom")).not.toBeInTheDocument();
  });

  it("points to Controls when the hours don't fit the new timezone", async () => {
    state.timezoneError = new ApiError(
      400,
      "Active hours that extend close to midnight aren't supported yet for " +
        "this phone's timezone. Please choose an earlier end time.",
    );
    renderPhone();
    await userEvent.click(
      screen.getByRole("button", { name: "Change timezone" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Your phone's hours don't fit that timezone yet",
    );
    expect(screen.getByRole("link", { name: "Controls" })).toHaveAttribute(
      "href",
      "/controls",
    );
  });

  it("leaves the timezone out until it is known", () => {
    state.timezone = undefined;
    renderPhone();
    expect(
      screen.queryByRole("button", { name: "Change timezone" }),
    ).not.toBeInTheDocument();
  });

  it("starts setup for another phone", () => {
    renderPhone();
    expect(
      screen.getByRole("link", { name: "Add another phone" }),
    ).toHaveAttribute("href", "/setup");
  });

  it("points to setup when there is no phone", () => {
    state.dids = [];
    renderPhone();
    expect(screen.getByText("No phone is set up yet.")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Set up a phone" }),
    ).toHaveAttribute("href", "/setup");
  });

  it("offers to continue setup that is under way", () => {
    state.dids = [];
    state.wizard = { path: "full", current_step: "sub_account" };
    renderPhone();
    expect(screen.getByText(/almost ready/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Continue setup" }),
    ).toHaveAttribute("href", "/setup");
    expect(
      screen.queryByRole("link", { name: "Set up a phone" }),
    ).not.toBeInTheDocument();
  });

  describe("naming the phone", () => {
    it("shows the household's own name for it", () => {
      state.dids = [{ ...state.dids[0], friendly_name: "Playroom" }];
      renderPhone();
      expect(screen.getByLabelText("Phone name")).toHaveValue("Playroom");
    });

    it("saves a new name when the field is left", async () => {
      renderPhone();
      await userEvent.type(screen.getByLabelText("Phone name"), " Playroom  ");
      await userEvent.tab();
      expect(rename).toHaveBeenCalledWith(
        "3035550142",
        "Playroom",
        expect.anything(),
      );
    });

    it("does not save a name that has not changed", async () => {
      state.dids = [{ ...state.dids[0], friendly_name: "Playroom" }];
      renderPhone();
      await userEvent.click(screen.getByLabelText("Phone name"));
      await userEvent.tab();
      expect(rename).not.toHaveBeenCalled();
    });

    it("says so when the name could not be saved", () => {
      state.renameError = true;
      renderPhone();
      expect(screen.getByRole("alert")).toHaveTextContent(
        "We couldn't save the name.",
      );
    });
  });

  describe("911 address", () => {
    it("shows the address on file", () => {
      renderPhone();
      expect(
        screen.getByText("100 Example St, Apartment 2B"),
      ).toBeInTheDocument();
      expect(screen.getByText("Denver, CO 80202")).toBeInTheDocument();
      expect(screen.getByText("On file")).toBeInTheDocument();
    });

    it("shows an address with no unit plainly", () => {
      e911.data = {
        configured: true,
        address: { ...ADDRESS, address_number: "", address_type: "House" },
      };
      renderPhone();
      expect(screen.getByText("100 Example St")).toBeInTheDocument();
    });

    it("warns when there is none and says what that means", () => {
      e911.data = { configured: false, address: null };
      renderPhone();
      expect(screen.getByRole("alert")).toHaveTextContent(
        "No 911 address is on file.",
      );
      expect(screen.getByText(/may not connect/)).toBeInTheDocument();
    });

    it("does not call a failed check a missing address", async () => {
      e911.data = undefined;
      renderPhone();
      expect(
        screen.getByText("We couldn't check the 911 address just now."),
      ).toBeInTheDocument();
      expect(
        screen.queryByText("No 911 address is on file."),
      ).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Try again" }));
      expect(e911.refetch).toHaveBeenCalledOnce();
    });

    it("opens the address on file for changing, unit and type included", async () => {
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      expect(screen.getByLabelText("Street name")).toHaveValue("Example St");
      expect(screen.getByLabelText("Apartment, suite or unit")).toHaveValue(
        "2B",
      );
      expect(screen.getByLabelText("Kind of unit")).toHaveValue("2");
      expect(screen.getByLabelText("First name")).toHaveValue("Sam");
      expect(screen.getByLabelText("Last name")).toHaveValue("Rivera");
      // Changing an address is not a new charge.
      expect(screen.queryByText(/\$1\.50/)).not.toBeInTheDocument();
    });

    it("saves a changed address and keeps the unit", async () => {
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      const street = screen.getByLabelText("Street number");
      await userEvent.clear(street);
      await userEvent.type(street, "200");
      await userEvent.click(
        screen.getByRole("button", { name: "Save address" }),
      );
      expect(saveAddress.mutate).toHaveBeenCalledOnce();
      expect(saveAddress.mutate.mock.calls[0][0]).toMatchObject({
        full_name: "Sam Rivera",
        street_number: "200",
        street_name: "Example St",
        address_number: "2B",
        address_type: "2",
        zip_code: "80202",
      });
    });

    it("offers to add an address when there is none, and states the cost", async () => {
      e911.data = { configured: false, address: null };
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Add an address" }),
      );
      expect(screen.getByText(/\$1\.50 to set up/)).toBeInTheDocument();
      expect(screen.getByLabelText("Street name")).toHaveValue("");
    });

    it("says the old address stands when a change is refused", async () => {
      saveAddress.isError = true;
      saveAddress.error = new Error(
        "That address wasn't accepted as a 911 location. Check it and try again.",
      );
      saveAddress.errorMessage =
        "That address wasn't accepted as a 911 location. Check it and try again.";
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      expect(screen.getByRole("alert")).toHaveTextContent(
        /wasn't accepted as a 911 location.*already on file is unchanged/,
      );
    });

    it("does not claim the old address stands when the outcome is unknown", async () => {
      saveAddress.isError = true;
      saveAddress.outcomeUnknown = true;
      saveAddress.error = new Error(
        "We couldn't confirm whether the address was saved.",
      );
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent(
        "We don't know if this address was saved",
      );
      expect(alert).not.toHaveTextContent(/unchanged/);

      await userEvent.click(
        screen.getByRole("button", { name: "Check the address on file" }),
      );
      expect(e911.refetch).toHaveBeenCalledOnce();
      expect(screen.queryByLabelText("Street name")).not.toBeInTheDocument();
    });

    it("keeps the contact email on file rather than the signed-in one", async () => {
      e911.data = {
        configured: true,
        address: { ...ADDRESS, email: "pat@example.com" },
      };
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      expect(screen.getByLabelText("Email")).toHaveValue("pat@example.com");
    });

    it("falls back to the signed-in email when none is on file", async () => {
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      expect(screen.getByLabelText("Email")).toHaveValue("sam@example.com");
    });

    it("limits each field to what the address can hold", async () => {
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      expect(screen.getByLabelText("Street name")).toHaveAttribute(
        "maxlength",
        "100",
      );
      expect(screen.getByLabelText("ZIP")).toHaveAttribute("maxlength", "10");
      expect(screen.getByLabelText("State")).toHaveAttribute("maxlength", "2");
    });

    it("leaves without saving on Cancel", async () => {
      renderPhone();
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(saveAddress.mutate).not.toHaveBeenCalled();
      expect(screen.getByText("On file")).toBeInTheDocument();
    });

    it("says it is checking while the address loads", () => {
      e911.data = undefined;
      e911.isLoading = true;
      renderPhone();
      expect(
        screen.getByText("Checking the address on file…"),
      ).toBeInTheDocument();
    });
  });

  describe("after a save whose outcome is unknown", () => {
    it("shows a check in progress, not the address held from before", async () => {
      saveAddress.isError = true;
      saveAddress.outcomeUnknown = true;
      const view = render(
        <MemoryRouter>
          <YourPhone />
        </MemoryRouter>,
      );
      await userEvent.click(
        screen.getByRole("button", { name: "Change address" }),
      );
      e911.isFetching = true;
      await userEvent.click(
        screen.getByRole("button", { name: "Check the address on file" }),
      );
      view.rerender(
        <MemoryRouter>
          <YourPhone />
        </MemoryRouter>,
      );

      expect(e911.refetch).toHaveBeenCalled();
      expect(
        screen.getByText("Checking the address on file…"),
      ).toBeInTheDocument();
      expect(screen.queryByText("On file")).not.toBeInTheDocument();
    });

    it("says the check failed rather than showing an older answer", () => {
      e911.isError = true; // an earlier answer is still held in e911.data
      renderPhone();
      expect(
        screen.getByText("We couldn't check the 911 address just now."),
      ).toBeInTheDocument();
      expect(screen.queryByText("On file")).not.toBeInTheDocument();
    });
  });
});
