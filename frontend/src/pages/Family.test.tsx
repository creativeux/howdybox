import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../api/generated/models";
import type { AuthContextValue } from "../contexts/auth-context-value";
import { TestEditionProvider } from "../test/edition";
import { Family } from "./Family";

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

vi.mock("../hooks/useAuth", () => ({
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
  invitations?: unknown;
  incoming?: unknown;
}

function stubFetch(scenario: FetchScenario) {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    const u = String(url);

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
      <TestEditionProvider edition={edition} isLoading={isLoading}>
        <Family />
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("Family", () => {
  beforeEach(() => {
    refreshUser.mockClear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the page header", () => {
    stubFetch({});
    renderFamily();
    expect(
      screen.getByRole("heading", { name: "Family", level: 1 }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Manage who has access to your household"),
    ).toBeInTheDocument();
  });

  it("renders the members list once loaded", async () => {
    stubFetch({ members });
    renderFamily();

    expect(await screen.findByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("Bob")).toBeInTheDocument();
    expect(screen.getByText("alice@example.com")).toBeInTheDocument();
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();
  });

  it("marks the current user with a 'you' label", async () => {
    stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");
    expect(screen.getByText("you")).toBeInTheDocument();
  });

  it("shows a loading skeleton while members load", () => {
    const { container } = (() => {
      stubFetch({ membersHang: true });
      return renderFamily();
    })();

    expect(container.querySelectorAll(".animate-pulse").length).toBe(2);
  });

  it("shows an error message when members fail to load", async () => {
    stubFetch({ membersError: true });
    renderFamily();

    expect(
      await screen.findByText("Failed to load members"),
    ).toBeInTheDocument();
  });

  it("renders pending invitations", async () => {
    stubFetch({ members, invitations: [pendingInvitation] });
    renderFamily();

    expect(await screen.findByText("Pending invitations")).toBeInTheDocument();
    expect(screen.getByText("carol@example.com")).toBeInTheDocument();
    expect(screen.getByText("Pending")).toBeInTheDocument();
  });

  it("does not render the pending section when there are none", async () => {
    stubFetch({ members, invitations: [] });
    renderFamily();

    await screen.findByText("Alice");
    expect(screen.queryByText("Pending invitations")).not.toBeInTheDocument();
  });

  it("renders incoming invitations when present", async () => {
    stubFetch({
      members,
      incoming: [
        {
          id: "in-1",
          account_name: "Smith Household",
          invited_by: { id: "user-9", name: "Sam" },
          created_at: "2026-03-01T00:00:00Z",
          your_phone_count: 0,
          your_account_name: "Alice Household",
        },
      ],
    });
    renderFamily();

    expect(await screen.findByText("You've been invited")).toBeInTheDocument();
    expect(screen.getByText("Join Smith Household")).toBeInTheDocument();
    expect(screen.getByText("Invited by Sam")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept" })).toBeInTheDocument();
  });

  it("submits the invite form and POSTs the email", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");

    const input = screen.getByPlaceholderText("Enter email address");
    await user.type(input, "new@example.com");
    await user.click(screen.getByRole("button", { name: "Invite" }));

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

    const input = screen.getByPlaceholderText(
      "Enter email address",
    ) as HTMLInputElement;
    await user.type(input, "new@example.com");
    await user.click(screen.getByRole("button", { name: "Invite" }));

    await waitFor(() => expect(input.value).toBe(""));
  });

  it("keeps the Invite button disabled until an email is entered", async () => {
    const user = userEvent.setup();
    stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");

    const button = screen.getByRole("button", { name: "Invite" });
    expect(button).toBeDisabled();

    await user.type(
      screen.getByPlaceholderText("Enter email address"),
      "x@y.com",
    );
    expect(button).toBeEnabled();
  });

  it("fires a cancel DELETE when cancelling a pending invitation", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({
      members,
      invitations: [pendingInvitation],
    });
    renderFamily();

    await screen.findByText("carol@example.com");

    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/inv-1"),
        expect.objectContaining({ method: "DELETE" }),
      ),
    );
  });

  it("accepts an incoming invitation and refreshes the user", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({
      members,
      incoming: [
        {
          id: "in-1",
          account_name: "Smith Household",
          invited_by: { id: "user-9", name: "Sam" },
          created_at: "2026-03-01T00:00:00Z",
          your_phone_count: 0,
          your_account_name: "Alice Household",
        },
      ],
    });
    renderFamily();

    await screen.findByText("Join Smith Household");

    await user.click(screen.getByRole("button", { name: "Accept" }));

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
    const fetchMock = stubFetch({
      members,
      incoming: [
        {
          id: "in-1",
          account_name: "Smith Household",
          invited_by: { id: "user-9", name: "Sam" },
          created_at: "2026-03-01T00:00:00Z",
          your_phone_count: 0,
          your_account_name: "Alice Household",
        },
      ],
    });
    renderFamily();

    await screen.findByText("Join Smith Household");

    await user.click(screen.getByRole("button", { name: "Decline" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/in-1/decline"),
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });

  it("renders the member count badge", async () => {
    stubFetch({ members });
    renderFamily();

    await screen.findByText("Alice");
    const membersHeading = screen.getByText("Members");
    const section = membersHeading.closest("section") as HTMLElement;
    expect(within(section).getByText("2")).toBeInTheDocument();
  });
});

describe("Family — shared tenancy (S6)", () => {
  const incomingWithPhones = [
    {
      id: "in-1",
      account_name: "Smith Household",
      invited_by: { id: "user-9", name: "Sam" },
      created_at: "2026-03-01T00:00:00Z",
      your_phone_count: 2,
      your_account_name: "Alice Household",
    },
  ];
  const moveLine = /will move from/;

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the move line under dedicated tenancy", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({ provider_tenancy: "dedicated" });
    await screen.findByText("Join Smith Household");
    expect(screen.getByText(moveLine)).toBeInTheDocument();
  });

  it("shows the move line while the edition is loading", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({}, true);
    await screen.findByText("Join Smith Household");
    expect(screen.getByText(moveLine)).toBeInTheDocument();
  });

  it("hides the move line under shared tenancy", async () => {
    stubFetch({ members, incoming: incomingWithPhones });
    renderFamily({ provider_tenancy: "shared" });
    await screen.findByText("Join Smith Household");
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
    await screen.findByText("Join Smith Household");

    await user.click(screen.getByRole("button", { name: "Accept" }));

    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(refreshUser).not.toHaveBeenCalled();
  });
});

describe("Family — invite help text", () => {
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
