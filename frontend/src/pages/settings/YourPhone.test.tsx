import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { YourPhone } from "./YourPhone";

const setTimezone = vi.fn();

const state = vi.hoisted(() => ({
  dids: [] as { did: string; description: string }[],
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
    expect(screen.getByText("Kitchen rotary")).toBeInTheDocument();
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
});
