import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthContext, type AuthUser } from "../../contexts/auth-context-value";
import { TEST_USER, testAuth } from "../../test/auth";
import { Account } from "./Account";

const profile = vi.hoisted(() => ({
  updateName: vi.fn(),
  isError: false,
}));
vi.mock("../../hooks/useUpdateProfile", () => ({
  useUpdateProfile: () => ({
    updateName: profile.updateName,
    isPending: false,
    isError: profile.isError,
    reset: () => {},
  }),
}));

const emailSetup = vi.hoisted(() => ({
  passwordResetEmail: false,
  sendConfirmation: vi.fn(),
  isSuccess: false,
}));
vi.mock("../../hooks/useAuthConfig", () => ({
  useAuthConfig: () => ({
    data: {
      password_auth_enabled: true,
      oauth_providers: [],
      registration_open: true,
      password_reset_email: emailSetup.passwordResetEmail,
    },
  }),
}));
vi.mock("../../hooks/useEmailConfirmation", () => ({
  useSendConfirmation: () => ({
    sendConfirmation: emailSetup.sendConfirmation,
    isPending: false,
    isSuccess: emailSetup.isSuccess,
    error: null,
  }),
}));

function renderAccount(user: Partial<AuthUser> = {}, logout = vi.fn()) {
  render(
    <MemoryRouter>
      <AuthContext.Provider
        value={testAuth({ logout, user: { ...TEST_USER, ...user } })}
      >
        <Account />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
  return logout;
}

describe("Account", () => {
  beforeEach(() => {
    profile.updateName.mockReset();
    profile.isError = false;
    emailSetup.passwordResetEmail = false;
    emailSetup.sendConfirmation.mockReset();
    emailSetup.isSuccess = false;
  });

  it("says nothing about confirmation when email isn't set up", () => {
    renderAccount({ sign_in_methods: ["password"], email_verified: false });
    expect(screen.queryByText("Email confirmed")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Send confirmation link" }),
    ).not.toBeInTheDocument();
  });

  it("offers to confirm an unconfirmed address", async () => {
    emailSetup.passwordResetEmail = true;
    renderAccount({ sign_in_methods: ["password"], email_verified: false });
    expect(screen.getByText("Email confirmed")).toBeInTheDocument();
    expect(screen.getByText("Not yet")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Send confirmation link" }),
    );
    expect(emailSetup.sendConfirmation).toHaveBeenCalled();
  });

  it("says where the link went", () => {
    emailSetup.passwordResetEmail = true;
    emailSetup.isSuccess = true;
    renderAccount({ sign_in_methods: ["password"], email_verified: false });
    expect(
      screen.getByText(/We've sent a link to sam@example.com/),
    ).toBeInTheDocument();
  });

  it("shows a confirmed address as confirmed", () => {
    emailSetup.passwordResetEmail = true;
    renderAccount({ sign_in_methods: ["password"], email_verified: true });
    expect(screen.getByText("Yes")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Send confirmation link" }),
    ).not.toBeInTheDocument();
  });

  it("shows who is signed in", () => {
    renderAccount();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your account" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Sam Rivera");
    expect(screen.getByText("sam@example.com")).toBeInTheDocument();
  });

  it("says how the person signs in", () => {
    renderAccount({ sign_in_methods: ["password", "google"] });
    expect(screen.getByText("Email and password, Google")).toBeInTheDocument();
  });

  it("leaves the sign-in line out when the server does not say", () => {
    renderAccount();
    expect(screen.queryByText("You sign in with")).not.toBeInTheDocument();
  });

  it("offers to save only once the name has changed", async () => {
    renderAccount();
    expect(
      screen.queryByRole("button", { name: "Save name" }),
    ).not.toBeInTheDocument();

    const name = screen.getByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "  Sam   R. ");
    await userEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(profile.updateName).toHaveBeenCalledWith(
      "Sam R.",
      expect.anything(),
    );
  });

  it("does not save an empty name", async () => {
    renderAccount();
    await userEvent.clear(screen.getByLabelText("Name"));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a name.");
    expect(screen.getByRole("button", { name: "Save name" })).toBeDisabled();
  });

  it("says so when the name could not be saved", () => {
    profile.isError = true;
    renderAccount();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't save your name.",
    );
  });

  it("does not offer to change the email", () => {
    renderAccount();
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
  });

  it("leads back to Settings", () => {
    renderAccount();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
  });

  it("signs out", async () => {
    const logout = renderAccount();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(logout).toHaveBeenCalledOnce();
  });
});
