import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../../api/generated/models";
import type { AuthContextValue } from "../../contexts/auth-context-value";
import { TestEditionProvider } from "../../test/edition";
import { FamilySettings } from "./FamilySettings";

const refreshUser = vi.fn().mockResolvedValue(undefined);

const mockAuth: AuthContextValue = {
  user: {
    id: "user-1",
    email: "alice@example.com",
    name: "Alice",
    avatar_url: "",
    role: "owner",
    has_provider_connection: true,
    has_voipms_credentials: true,
  },
  isLoading: false,
  isAuthenticated: true,
  login: vi.fn(),
  loginWithPassword: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  refreshUser,
};

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => mockAuth,
}));

const members = [
  {
    id: "user-1",
    email: "alice@example.com",
    name: "Alice",
    avatar_url: "",
    joined_at: "2026-01-01T00:00:00Z",
  },
  {
    id: "user-2",
    email: "bob@example.com",
    name: "Bob",
    avatar_url: "",
    joined_at: "2026-02-01T00:00:00Z",
  },
];

const pendingInvitation = {
  id: "inv-1",
  email: "carol@example.com",
  status: "pending",
  invited_by: { id: "user-1", name: "Alice" },
  created_at: "2026-03-01T00:00:00Z",
};

interface FetchScenario {
  members?: unknown;
  membersError?: boolean;
  membersHang?: boolean;
  /** Status for DELETE /api/account/members/:id (default 204). */
  removeStatus?: number;
  invitations?: unknown;
  incoming?: unknown;
}

function stubFetch(scenario: FetchScenario) {
  const fetchMock = vi
    .fn()
    .mockImplementation((url: string, init?: RequestInit) => {
      const u = String(url);

      if (u.includes("/api/account/members/") && init?.method === "DELETE") {
        const status = scenario.removeStatus ?? 204;
        return Promise.resolve({
          ok: status < 400,
          status,
          json: () => Promise.resolve({ detail: "Member not found" }),
        });
      }

      if (u.includes("/api/account/invitations/incoming")) {
        return jsonOk(scenario.incoming ?? []);
      }
      if (u.includes("/api/account/invitations")) {
        return jsonOk(scenario.invitations ?? []);
      }
      if (u.includes("/api/account/members")) {
        if (scenario.membersHang) {
          return new Promise(() => {});
        }
        if (scenario.membersError) {
          return Promise.resolve({
            ok: false,
            status: 500,
            json: () => Promise.resolve({ detail: "boom" }),
          });
        }
        return jsonOk(scenario.members ?? members);
      }
      return jsonOk({});
    });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function jsonOk(data: unknown) {
  return Promise.resolve({
    ok: true,
    status: 200,
    json: () => Promise.resolve(data),
  });
}

function renderFamily(
  edition: Partial<EditionResponse> = {},
  isLoading = false,
) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <TestEditionProvider edition={edition} isLoading={isLoading}>
          <FamilySettings />
        </TestEditionProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const incomingInvitation = {
  id: "in-1",
  account_name: "Smith Household",
  invited_by: { id: "user-9", name: "Sam" },
  created_at: "2026-03-01T00:00:00Z",
  your_phone_count: 0,
  your_account_name: "Alice Household",
};
const INVITED = "Sam invited you to join Smith Household.";

describe("FamilySettings", () => {
  beforeEach(() => {
    refreshUser.mockClear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the page heading and a way back to Settings", () => {
    stubFetch({});
    renderFamily();
    expect(
      screen.getByRole("heading", { name: "Family", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
  });

  it("renders the members list once loaded", async () => {
    stubFetch({ members });
    renderFamily();

    expect(await screen.findByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("Bob")).toBeInTheDocument();
    expect(screen.getByText(/alice@example\.com/)).toBeInTheDocument();
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();
  });

  it("lists the current user first and marks them as you", async () => {
    stubFetch({ members: [...members].reverse() });
    renderFamily();

    await screen.findByText("Alice");
    expect(screen.getByText("alice@example.com · you")).toBeInTheDocument();
    const names = screen.getAllByText(/^(Alice|Bob)$/);
    expect(names.map((n) => n.textContent)).toEqual(["Alice", "Bob"]);
  });

  it("says members are loading", () => {
    stubFetch({ membersHang: true });
    renderFamily();
    expect(screen.getByText("Loading members…")).toBeInTheDocument();
  });

  it("shows an error message when members fail to load", async () => {
    stubFetch({ membersError: true });
    renderFamily();

    expect(
      await screen.findByText(
        "We couldn't load the members. Try again in a moment.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("boom")).not.toBeInTheDocument();
  });

  it("shows the member count", async () => {
    stubFetch({ members });
    renderFamily();

    expect(
      await screen.findByRole("heading", { name: "Members (2)" }),
    ).toBeInTheDocument();
  });

  it("renders invitations still waiting for an answer", async () => {
    stubFetch({ members, invitations: [pendingInvitation] });
    renderFamily();

    expect(
      await screen.findByRole("heading", { name: "Waiting for an answer" }),
    ).toBeInTheDocument();
    expect(screen.getByText("carol@example.com")).toBeInTheDocument();
    expect(screen.getByText(/^Invited/)).toBeInTheDocument();
  });

  it("leaves out answered and cancelled invitations", async () => {
    stubFetch({
      members,
      invitations: [{ ...pendingInvitation, status: "cancelled" }],
    });
    renderFamily();

    await screen.findByText("Alice");
    expect(screen.queryByText("Waiting for an answer")).not.toBeInTheDocument();
    expect(screen.queryByText("carol@example.com")).not.toBeInTheDocument();
  });

  it("renders invitations for you when present", async () => {
    stubFetch({ members, incoming: [incomingInvitation] });
    renderFamily();

    expect(
      await screen.findByRole("heading", { name: "Invitations for you" }),
    ).toBeInTheDocument();
    expect(screen.getByText(INVITED)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Accept/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Decline/ })).toBeInTheDocument();
  });

  it("submits the invite form and POSTs the email", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");

    await user.type(screen.getByLabelText("Email"), "new@example.com");
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ email: "new@example.com" }),
        }),
      ),
    );
  });

  it("clears the input after a successful invite", async () => {
    const user = userEvent.setup();
    stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");

    const input = screen.getByLabelText("Email");
    await user.type(input, "new@example.com");
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    await waitFor(() => expect(input).toHaveValue(""));
  });

  it("keeps Send invitation disabled until an email is entered", async () => {
    const user = userEvent.setup();
    stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");

    const button = screen.getByRole("button", { name: "Send invitation" });
    expect(button).toBeDisabled();

    await user.type(screen.getByLabelText("Email"), "x@example.com");
    expect(button).toBeEnabled();
  });

  it("says why an invitation was refused", async () => {
    const user = userEvent.setup();
    const base = stubFetch({ members });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string, init?: RequestInit) => {
        if (init?.method === "POST") {
          return Promise.resolve({
            ok: false,
            status: 400,
            json: () =>
              Promise.resolve({
                detail: "Maximum pending invitations reached",
              }),
          });
        }
        return base(url, init);
      }),
    );
    renderFamily();
    await screen.findByText("Alice");

    await user.type(screen.getByLabelText("Email"), "new@example.com");
    await user.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Maximum pending invitations reached",
    );
  });

  it("fires a cancel DELETE when cancelling a pending invitation", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({
      members,
      invitations: [pendingInvitation],
    });
    renderFamily();

    await screen.findByText("carol@example.com");

    await user.click(
      screen.getByRole("button", {
        name: "Cancel the invitation for carol@example.com",
      }),
    );

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/inv-1"),
        expect.objectContaining({ method: "DELETE" }),
      ),
    );
  });

  it("accepts an incoming invitation and refreshes the user", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({ members, incoming: [incomingInvitation] });
    renderFamily();

    await screen.findByText(INVITED);

    await user.click(screen.getByRole("button", { name: /Accept/ }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/in-1/accept"),
        expect.objectContaining({ method: "POST" }),
      ),
    );
    await waitFor(() => expect(refreshUser).toHaveBeenCalled());
  });

  it("declines an incoming invitation", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({ members, incoming: [incomingInvitation] });
    renderFamily();

    await screen.findByText(INVITED);

    await user.click(screen.getByRole("button", { name: /Decline/ }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/in-1/decline"),
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });
});

describe("FamilySettings: shared tenancy (S6)", () => {
  const incomingWithPhones = [{ ...incomingInvitation, your_phone_count: 2 }];
  const moveLine = /will move from/;

  beforeEach(() => {
    refreshUser.mockClear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the move line under dedicated tenancy", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({ provider_tenancy: "dedicated" });
    await screen.findByText(INVITED);
    expect(screen.getByText(moveLine)).toHaveTextContent(
      "Your 2 phones will move from Alice Household to Smith Household.",
    );
  });

  it("shows the move line while the edition is loading", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({}, true);
    await screen.findByText(INVITED);
    expect(screen.getByText(moveLine)).toBeInTheDocument();
  });

  it("hides the move line under shared tenancy", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({ provider_tenancy: "shared" });
    await screen.findByText(INVITED);
    expect(screen.queryByText(moveLine)).not.toBeInTheDocument();
  });

  it("hides the move line when you have no phones", async () => {
    stubFetch({ members, incoming: [incomingInvitation] });
    renderFamily({ provider_tenancy: "dedicated" });
    await screen.findByText(INVITED);
    expect(screen.queryByText(moveLine)).not.toBeInTheDocument();
  });

  it("shows the 409 detail when the accept is refused", async () => {
    const user = userEvent.setup();
    const detail =
      "You're the only member of your current household, so you can't leave it to join another.";
    const base = stubFetch({ members, incoming: incomingWithPhones });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string, init?: RequestInit) => {
        if (String(url).includes("/accept")) {
          return Promise.resolve({
            ok: false,
            status: 409,
            json: () => Promise.resolve({ detail }),
          });
        }
        return base(url, init);
      }),
    );
    renderFamily({ provider_tenancy: "shared" });
    await screen.findByText(INVITED);

    await user.click(screen.getByRole("button", { name: /Accept/ }));

    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(refreshUser).not.toHaveBeenCalled();
  });
});

describe("FamilySettings: invite help text", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("says HowdyBox sends no email", () => {
    stubFetch({});
    renderFamily();
    expect(
      screen.getByText(
        /HowdyBox doesn't send an email, so let them know yourself\./,
      ),
    ).toBeInTheDocument();
  });
});

describe("FamilySettings: password reset links", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    mockAuth.user!.sign_in_methods = undefined;
  });

  beforeEach(() => {
    mockAuth.user!.sign_in_methods = ["password"];
  });

  const withMethods = [
    { ...members[0], sign_in_methods: ["password"] },
    { ...members[1], sign_in_methods: ["password"] },
    {
      id: "user-3",
      email: "gina@example.com",
      name: "Gina",
      avatar_url: "",
      joined_at: "2026-03-01T00:00:00Z",
      sign_in_methods: ["google"],
    },
  ];

  function stubWithLink(status = 201, detail = "Member not found") {
    const base = stubFetch({ members: withMethods });
    const fetchMock = vi
      .fn()
      .mockImplementation((url: string, init?: RequestInit) => {
        if (String(url).includes("/password-reset-link")) {
          return Promise.resolve({
            ok: status < 400,
            status,
            json: () =>
              Promise.resolve(
                status < 400
                  ? {
                      url: "https://app.example.com/reset-password#token=abc123",
                      expires_at: "2026-12-08T16:30:00+00:00",
                    }
                  : { detail },
              ),
          });
        }
        return base(url, init);
      });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  async function makeLinkForBob(
    user: ReturnType<typeof userEvent.setup>,
    password = "my-own-pass",
  ) {
    await user.click(
      await screen.findByRole("button", {
        name: "Make a password reset link for Bob",
      }),
    );
    const field = await screen.findByLabelText("Your password");
    expect(field).toHaveAttribute("autocomplete", "current-password");
    await user.type(field, password);
    await user.click(screen.getByRole("button", { name: "Make link" }));
  }

  it("offers a reset link only for other members who have a password", async () => {
    stubWithLink();
    renderFamily();
    expect(
      await screen.findByRole("button", {
        name: "Make a password reset link for Bob",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: "Make a password reset link for Alice",
      }),
    ).toBeNull();
    expect(
      screen.queryByRole("button", {
        name: "Make a password reset link for Gina",
      }),
    ).toBeNull();
    expect(
      screen.getByText("gina@example.com · signs in with Google"),
    ).toBeInTheDocument();
  });

  it("offers nothing to a member who has no password", async () => {
    mockAuth.user!.sign_in_methods = ["google"];
    stubWithLink();
    renderFamily();
    await screen.findByText("bob@example.com");
    expect(
      screen.queryByRole("button", {
        name: "Make a password reset link for Bob",
      }),
    ).toBeNull();
    expect(
      screen.getByText(
        /Only members who sign in with a password can make reset links/,
      ),
    ).toBeInTheDocument();
  });

  it("asks for your own password, then shows the link once", async () => {
    const user = userEvent.setup();
    const fetchMock = stubWithLink();
    renderFamily();
    await makeLinkForBob(user);

    expect(
      await screen.findByText(
        "https://app.example.com/reset-password#token=abc123",
      ),
    ).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/password-reset-link"),
    );
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      password: "my-own-pass",
    });
    expect(screen.queryByLabelText("Your password")).toBeNull();
    expect(screen.getByText("Password reset link for Bob")).toBeInTheDocument();
    expect(
      screen.getByText(/It works once, for\s+24 hours/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Copy the reset link for Bob" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(
      screen.queryByText("https://app.example.com/reset-password#token=abc123"),
    ).toBeNull();
  });

  it("keeps the dialog open and says so when the password is wrong", async () => {
    const user = userEvent.setup();
    stubWithLink(403, "We couldn't confirm your password.");
    renderFamily();
    await makeLinkForBob(user, "wrong");
    expect(
      await screen.findByText("We couldn't confirm your password."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Your password")).toBeInTheDocument();
    expect(screen.queryByText(/reset-password#token=/)).toBeNull();
  });

  it("makes nothing when cancelled", async () => {
    const user = userEvent.setup();
    const fetchMock = stubWithLink();
    renderFamily();
    await user.click(
      await screen.findByRole("button", {
        name: "Make a password reset link for Bob",
      }),
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("Your password")).toBeNull();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/password-reset-link"),
      ),
    ).toBe(false);
  });
});
