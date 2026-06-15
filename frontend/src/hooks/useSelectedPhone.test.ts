import { renderHook } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import {
  PhoneContext,
  type PhoneContextValue,
} from "../contexts/phone-context-value";
import { useSelectedPhone } from "./useSelectedPhone";

describe("useSelectedPhone", () => {
  it("throws when used outside a PhoneProvider", () => {
    // Suppress the expected React error boundary console output.
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});

    expect(() => renderHook(() => useSelectedPhone())).toThrow(
      "useSelectedPhone must be used within a PhoneProvider",
    );

    spy.mockRestore();
  });

  it("returns the context value when wrapped in a provider", () => {
    const setSelectedDid = vi.fn();
    const contextValue: PhoneContextValue = {
      dids: [
        { did: "3035551234", description: "Kitchen" },
        { did: "3035555678", description: "Living Room" },
      ],
      isLoading: false,
      selectedDid: "3035551234",
      setSelectedDid,
    };

    function wrapper({ children }: { children: ReactNode }) {
      return createElement(
        PhoneContext.Provider,
        { value: contextValue },
        children,
      );
    }

    const { result } = renderHook(() => useSelectedPhone(), { wrapper });

    expect(result.current).toBe(contextValue);
    expect(result.current.selectedDid).toBe("3035551234");
    expect(result.current.dids).toHaveLength(2);
    expect(result.current.isLoading).toBe(false);
  });

  it("exposes setSelectedDid from the context", () => {
    const setSelectedDid = vi.fn();
    const contextValue: PhoneContextValue = {
      dids: [],
      isLoading: false,
      selectedDid: undefined,
      setSelectedDid,
    };

    function wrapper({ children }: { children: ReactNode }) {
      return createElement(
        PhoneContext.Provider,
        { value: contextValue },
        children,
      );
    }

    const { result } = renderHook(() => useSelectedPhone(), { wrapper });

    result.current.setSelectedDid("3035555678");
    expect(setSelectedDid).toHaveBeenCalledWith("3035555678");
  });
});
