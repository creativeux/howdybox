import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthContext } from "../../contexts/auth-context-value";
import {
  PhoneContext,
  type PhoneContextValue,
} from "../../contexts/phone-context-value";
import { testAuth } from "../../test/auth";
import { AppShell } from "./AppShell";

const health = vi.hoisted(() => ({
  current: {
    kind: "ready",
    tone: "success",
    title: "Your phone is ready to use.",
  },
}));
vi.mock("../../hooks/usePhoneHealth", () => ({
  usePhoneHealth: () => ({ health: health.current }),
}));

const ONE_PHONE = [{ did: "3035550142", description: "Kitchen rotary" }];
const TWO_PHONES = [
  ...ONE_PHONE,
  { did: "3035550177", description: "Upstairs phone" },
];

function renderShell({
  path = "/",
  phones = ONE_PHONE,
  logout = vi.fn(),
  setSelectedDid = vi.fn(),
}: {
  path?: string;
  phones?: PhoneContextValue["dids"];
  logout?: () => void;
  setSelectedDid?: (did: string) => void;
} = {}) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={testAuth({ logout })}>
        <PhoneContext.Provider
          value={{
            dids: phones,
            isLoading: false,
            selectedDid: phones[0]?.did,
            setSelectedDid,
          }}
        >
          <AppShell>
            <Routes>
              <Route path="/settings" element={<p>Settings screen</p>} />
              <Route path="*" element={<p>Screen</p>} />
            </Routes>
          </AppShell>
        </PhoneContext.Provider>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
  return { logout, setSelectedDid };
}

describe("AppShell", () => {
  afterEach(() => {
    health.current = {
      kind: "ready",
      tone: "success",
      title: "Your phone is ready to use.",
    };
  });

  it("stays quiet when the phone works", () => {
    renderShell({ path: "/calls" });
    expect(
      screen.queryByRole("link", { name: "Needs a look" }),
    ).not.toBeInTheDocument();
  });

  it("points to Home from other screens when the phone needs attention", () => {
    health.current = {
      kind: "not_connected",
      tone: "danger",
      title: "The phone isn't connected.",
    };
    renderShell({ path: "/calls" });
    expect(screen.getByRole("link", { name: "Needs a look" })).toHaveAttribute(
      "href",
      "/",
    );
  });

  it("does not repeat the problem on Home, which already shows it", () => {
    health.current = {
      kind: "balance_low",
      tone: "warning",
      title: "Your phone carrier balance is running low.",
    };
    renderShell({ path: "/" });
    expect(
      screen.queryByRole("link", { name: "Needs a look" }),
    ).not.toBeInTheDocument();
  });

  it("offers exactly Home, Calls and Controls in each primary navigation", () => {
    renderShell({ path: "/calls" });
    const navs = screen.getAllByRole("navigation", { name: "Primary" });
    expect(navs).toHaveLength(2);
    for (const nav of navs) {
      const links = within(nav).getAllByRole("link");
      expect(links.map((l) => l.textContent)).toEqual([
        "Home",
        "Calls",
        "Controls",
      ]);
      expect(within(nav).getByRole("link", { name: "Calls" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      expect(
        within(nav).getByRole("link", { name: "Home" }),
      ).not.toHaveAttribute("aria-current");
    }
  });

  it("keeps settings and sign out behind the account menu", async () => {
    const { logout } = renderShell();
    expect(screen.queryByText("Settings")).not.toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Account menu for Sam Rivera" }),
    );
    const menu = screen.getByRole("menu", { name: "Account" });
    expect(menu).toHaveTextContent("Sam Rivera");
    expect(menu).toHaveTextContent("sam@example.com");
    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((i) => i.textContent),
    ).toEqual(["Settings", "Sign out"]);

    await userEvent.click(
      within(menu).getByRole("menuitem", { name: "Settings" }),
    );
    expect(screen.getByText("Settings screen")).toBeInTheDocument();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Account menu for Sam Rivera" }),
    );
    await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(logout).toHaveBeenCalledTimes(1);
  });

  it("opens settings from the account menu with the Space key", async () => {
    renderShell();
    await userEvent.click(
      screen.getByRole("button", { name: "Account menu for Sam Rivera" }),
    );
    expect(screen.getByRole("menuitem", { name: "Settings" })).toHaveFocus();
    await userEvent.keyboard(" ");
    expect(screen.getByText("Settings screen")).toBeInTheDocument();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("shows no phone switcher for a household with one phone", () => {
    renderShell();
    expect(screen.queryByText("Kitchen rotary")).not.toBeInTheDocument();
  });

  it("switches phones when there is more than one", async () => {
    const { setSelectedDid } = renderShell({ phones: TWO_PHONES });
    await userEvent.click(
      screen.getByRole("button", { name: "Kitchen rotary" }),
    );
    const list = screen.getByRole("listbox", { name: "Choose a phone" });
    const options = within(list).getAllByRole("option");
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    expect(options[0]).toHaveTextContent("Showing");
    expect(options[1]).toHaveTextContent("(303) 555-0177");

    await userEvent.click(options[1]);
    expect(setSelectedDid).toHaveBeenCalledWith("3035550177");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("frames setup with only the logo and a way out", () => {
    renderShell({ path: "/setup", phones: TWO_PHONES });
    expect(
      screen.queryByRole("navigation", { name: "Primary" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Account menu/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Kitchen rotary")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Save and exit" })).toHaveAttribute(
      "href",
      "/",
    );
  });

  it("offers no Save and exit once setup is done", () => {
    renderShell({ path: "/setup/done" });
    expect(
      screen.queryByRole("link", { name: "Save and exit" }),
    ).not.toBeInTheDocument();
  });
});
