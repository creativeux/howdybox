import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ProviderTenancy } from "../api/generated/models";
import { TestEditionProvider } from "../test/edition";
import { DiagnosticsCard } from "./DiagnosticsCard";

vi.mock("../hooks/useDiagnostics", () => ({
  useDiagnostics: () => ({
    data: undefined,
    isLoading: true,
    isError: false,
    refetch: vi.fn(),
  }),
}));

function renderCard(tenancy: ProviderTenancy, isLoading = false) {
  return render(
    <TestEditionProvider
      edition={{ provider_tenancy: tenancy }}
      isLoading={isLoading}
    >
      <MemoryRouter>
        <DiagnosticsCard did="5551234567" />
      </MemoryRouter>
    </TestEditionProvider>,
  );
}

describe("DiagnosticsCard full-diagnostic link", () => {
  it("is present under dedicated tenancy", () => {
    renderCard("dedicated");
    expect(
      screen.getByRole("link", { name: /Full Diagnostic/ }),
    ).toHaveAttribute("href", "/diagnostic?trigger=true");
  });

  it("is hidden under shared tenancy", () => {
    renderCard("shared");
    expect(
      screen.queryByRole("link", { name: /Full Diagnostic/ }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Refresh")).toBeInTheDocument();
  });

  it("is hidden until the edition is known", () => {
    renderCard("dedicated", true);
    expect(
      screen.queryByRole("link", { name: /Full Diagnostic/ }),
    ).not.toBeInTheDocument();
  });
});
