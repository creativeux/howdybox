import {
  QueryClient,
  QueryClientProvider,
  useMutation,
} from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { useSettledMutate } from "./useSettledMutate";

function setup(mutationFn: (value: string) => Promise<string>) {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(
    () => useSettledMutate(useMutation({ mutationFn }).mutateAsync),
    { wrapper },
  );
}

describe("useSettledMutate", () => {
  it("reports success after the screen that sent the request has gone", async () => {
    let finish: ((value: string) => void) | null = null;
    const { result, unmount } = setup(
      () => new Promise<string>((resolve) => (finish = resolve)),
    );
    const onSuccess = vi.fn();
    result.current("a", { onSuccess });
    await waitFor(() => expect(finish).not.toBeNull());
    unmount();
    finish!("done");
    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith("done"));
  });

  it("reports failure with the error, after the screen has gone too", async () => {
    let refuse: ((error: Error) => void) | null = null;
    const { result, unmount } = setup(
      () => new Promise<string>((_, reject) => (refuse = reject)),
    );
    const onError = vi.fn();
    result.current("a", { onError });
    await waitFor(() => expect(refuse).not.toBeNull());
    unmount();
    const error = new Error("no");
    refuse!(error);
    await waitFor(() => expect(onError).toHaveBeenCalledWith(error));
  });

  it("does not leave a rejection unhandled when no callbacks are given", async () => {
    const mutationFn = vi.fn(() => Promise.reject(new Error("no")));
    const { result } = setup(mutationFn);
    result.current("a");
    await waitFor(() => expect(mutationFn).toHaveBeenCalled());
  });
});
