import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { WizardCompleteResponse } from "../../types/wizard";
import { CompletionStep } from "./CompletionStep";

const baseResult: WizardCompleteResponse = {
  phone_id: "phone-1",
  did: "3035551234",
  display_number: "+1 (303) 555-1234",
  friendly_name: "Kitchen Phone",
  pop_server: "denver.voip.ms",
  e911_configured: true,
  status: "active",
};

function renderCompletionStep(overrides: Partial<WizardCompleteResponse> = {}) {
  return render(
    <MemoryRouter>
      <CompletionStep result={{ ...baseResult, ...overrides }} />
    </MemoryRouter>,
  );
}

describe("CompletionStep", () => {
  it("renders the setup complete heading", () => {
    renderCompletionStep();
    expect(screen.getByText("Setup Complete!")).toBeInTheDocument();
    expect(screen.getByText("Your phone is ready to use.")).toBeInTheDocument();
  });

  it("renders the phone summary with number and server", () => {
    renderCompletionStep();
    expect(screen.getByText("+1 (303) 555-1234")).toBeInTheDocument();
    expect(screen.getByText("denver.voip.ms")).toBeInTheDocument();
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

  it("shows E911 as Configured when e911_configured is true", () => {
    renderCompletionStep({ e911_configured: true });
    expect(screen.getByText("Configured")).toBeInTheDocument();
  });

  it("shows E911 as Not configured when e911_configured is false", () => {
    renderCompletionStep({ e911_configured: false });
    expect(screen.getByText("Not configured")).toBeInTheDocument();
  });

  it("renders the dashboard link pointing to root", () => {
    renderCompletionStep();
    const link = screen.getByRole("link", { name: "Go to Dashboard" });
    expect(link).toHaveAttribute("href", "/");
  });

  it("renders the parental controls link to the phone detail page", () => {
    renderCompletionStep();
    const link = screen.getByRole("link", {
      name: /Set up Parental Controls/,
    });
    expect(link).toHaveAttribute("href", "/phones/3035551234");
  });
});
