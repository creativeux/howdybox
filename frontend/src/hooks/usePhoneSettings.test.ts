import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSaveE911Address } from "./usePhoneSettings";

const ADDRESS = {
  full_name: "Sam Rivera",
  street_number: "200",
  street_name: "Sample Ave",
  city: "Denver",
  state: "CO",
  zip_code: "80203",
  email: "sam@example.com",
  address_type: "House",
  country: "US",
};

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { mutations: { retry: false } },
  });
  return createElement(QueryClientProvider, { client }, children);
}

function answer(status: number, detail: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status,
      json: () => Promise.resolve({ detail }),
    }),
  );
}

async function saveAndFail() {
  const { result } = renderHook(() => useSaveE911Address("3035550142"), {
    wrapper,
  });
  act(() => result.current.mutate(ADDRESS));
  await waitFor(() => expect(result.current.isError).toBe(true));
  return result.current;
}

describe("useSaveE911Address", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it.each([
    [422, "That address wasn't accepted as a 911 location."],
    [502, "The address checked out but couldn't be saved."],
  ])("knows nothing changed after a %i", async (status, detail) => {
    answer(status, detail);
    const save = await saveAndFail();
    expect(save.outcomeUnknown).toBe(false);
    expect(save.error?.message).toBe(detail);
  });

  it("does not know the outcome when the save could not be confirmed", async () => {
    answer(504, "We couldn't confirm whether the address was saved.");
    expect((await saveAndFail()).outcomeUnknown).toBe(true);
  });

  it("does not know the outcome when no answer came back", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    expect((await saveAndFail()).outcomeUnknown).toBe(true);
  });

  it("treats a 502 that is not the server's own answer as unknown", async () => {
    // A proxy's error page: not JSON, so the server may have dropped
    // part-way through the save.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: () => Promise.reject(new SyntaxError("not json")),
      }),
    );
    const save = await saveAndFail();
    expect(save.outcomeUnknown).toBe(true);
  });

  it("turns a field-rule refusal into one plain sentence", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        json: () =>
          Promise.resolve({
            detail: [
              { loc: ["body", "state"], msg: "String should match pattern" },
              { loc: ["body", "email"], msg: "value is not a valid email" },
            ],
          }),
      }),
    );
    const save = await saveAndFail();
    expect(save.outcomeUnknown).toBe(false);
    expect(save.errorMessage).toBe("Check the state and the email.");
  });
});
