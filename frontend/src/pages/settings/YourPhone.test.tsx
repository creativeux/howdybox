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
vi.mock("../../hooks/usePhoneSettings", () => ({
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
    state.renameError = false;
    state.dids = [{ did: "3035550142", description: "Kitchen rotary" }];
    state.phonesLoading = false;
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
    it("says an address is on file", () => {
      state.dids = [{ ...state.dids[0], e911_configured: true }];
      renderPhone();
      expect(screen.getByText("An address is on file")).toBeInTheDocument();
      expect(screen.getByText("Set up")).toBeInTheDocument();
    });

    it("says when there is none and what that means", () => {
      state.dids = [{ ...state.dids[0], e911_configured: false }];
      renderPhone();
      expect(screen.getByText("No address on file")).toBeInTheDocument();
      expect(screen.getByText(/may not connect/)).toBeInTheDocument();
    });

    it("says nothing when it is not known", () => {
      state.dids = [{ ...state.dids[0], e911_configured: null }];
      renderPhone();
      expect(screen.queryByText("911 address")).not.toBeInTheDocument();
    });
  });
});
