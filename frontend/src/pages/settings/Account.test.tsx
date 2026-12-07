import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthContext } from "../../contexts/auth-context-value";
import { testAuth } from "../../test/auth";
import { Account } from "./Account";

function renderAccount(logout = vi.fn()) {
  render(
    <MemoryRouter>
      <AuthContext.Provider value={testAuth({ logout })}>
        <Account />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
  return logout;
}

describe("Account", () => {
  it("shows who is signed in", () => {
    renderAccount();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your account" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Sam Rivera")).toBeInTheDocument();
    expect(screen.getByText("sam@example.com")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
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
