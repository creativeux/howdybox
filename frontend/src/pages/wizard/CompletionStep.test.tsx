import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { WizardCompleteResponse } from "../../types/wizard";
import type { EditionResponse } from "../../api/generated/models";
import { TestEditionProvider } from "../../test/edition";
import { CompletionStep } from "./CompletionStep";

const baseResult: WizardCompleteResponse = {
  phone_id: "phone-1",
  did: "3035551234",
  display_number: "(303) 555-1234",
  friendly_name: "Kitchen Phone",
  pop_server: "denver.voip.ms",
  e911_configured: true,
  status: "active",
};

function renderCompletionStep(
  overrides: Partial<WizardCompleteResponse> = {},
  edition: Partial<EditionResponse> = {},
) {
  return render(
    <TestEditionProvider edition={edition}>
      <MemoryRouter>
        <CompletionStep result={{ ...baseResult, ...overrides }} />
      </MemoryRouter>
    </TestEditionProvider>,
  );
}

const refreshUser = vi.hoisted(() => vi.fn(async () => {}));
vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ refreshUser }),
}));

describe("CompletionStep", () => {
  it("renders the setup complete heading", () => {
    renderCompletionStep();
    expect(screen.getByText("Your phone is ready")).toBeInTheDocument();
    expect(screen.getByText(/Setup is complete/)).toBeInTheDocument();
  });

  it("renders the phone summary with number and server", () => {
    renderCompletionStep();
    expect(screen.getByText("(303) 555-1234")).toBeInTheDocument();
    expect(screen.getByText("denver.voip.ms")).toBeInTheDocument();
  });

  it("leaves the carrier's server out when the account is provided", () => {
    renderCompletionStep({}, { provider_tenancy: "shared" });
    expect(screen.getByText("(303) 555-1234")).toBeInTheDocument();
    expect(screen.queryByText("Carrier server")).not.toBeInTheDocument();
    expect(screen.queryByText(/voip\.ms/i)).not.toBeInTheDocument();
  });

  it("renders the friendly name when present", () => {
    renderCompletionStep();
    expect(screen.getByText("Name")).toBeInTheDocument();
    expect(screen.getByText("Kitchen Phone")).toBeInTheDocument();
  });

  it("omits the friendly name row when not present", () => {
    renderCompletionStep({ friendly_name: "" });
    expect(screen.queryByText("Name")).not.toBeInTheDocument();
  });

  it("calls the address a service address when the line is managed", () => {
    renderCompletionStep({}, { line_credentials_managed: true });
    expect(screen.getByText("Service address")).toBeInTheDocument();
    expect(screen.queryByText("911 address")).not.toBeInTheDocument();
  });

  it("shows E911 as Configured when e911_configured is true", () => {
    renderCompletionStep({ e911_configured: true });
    expect(screen.getByText("Set up")).toBeInTheDocument();
  });

  it("shows E911 as Not configured when e911_configured is false", () => {
    renderCompletionStep({ e911_configured: false });
    expect(screen.getByText("Not set up")).toBeInTheDocument();
  });

  it("renders the Home link pointing to root", () => {
    renderCompletionStep();
    const link = screen.getByRole("link", { name: "Go to Home" });
    expect(link).toHaveAttribute("href", "/");
  });

  it("links to Controls to choose who can call and when", () => {
    renderCompletionStep();
    const link = screen.getByRole("link", {
      name: "Choose who can call and when",
    });
    expect(link).toHaveAttribute("href", "/controls");
  });

  it("asks again whether the household has a phone, now that it does", () => {
    refreshUser.mockClear();
    renderCompletionStep();
    expect(refreshUser).toHaveBeenCalledOnce();
  });
});
