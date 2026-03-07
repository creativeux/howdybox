import { vi } from "vitest";

/**
 * Shared mock for useSelectedPhone hook.
 * Usage: `vi.mock("../hooks/useSelectedPhone", () => mockSelectedPhone);`
 */
export const mockSelectedPhone = {
  useSelectedPhone: () => ({
    dids: [{ did: "5551234567", description: "Test" }],
    isLoading: false,
    selectedDid: "5551234567",
    setSelectedDid: vi.fn(),
  }),
};
