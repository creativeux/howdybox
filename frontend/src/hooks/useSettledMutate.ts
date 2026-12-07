import { useCallback } from "react";

/** The callbacks a caller can pass with one change. */
export interface SettledOptions<TData, TError = Error> {
  onSuccess?: (data: TData) => void;
  onError?: (error: TError) => void;
}

/**
 * A `mutate` whose callbacks run whenever the request settles, even after
 * the screen that sent it has gone.
 *
 * TanStack Query drops the callbacks passed to `mutation.mutate` once the
 * component unmounts. A screen that saves as it changes (Controls) still has
 * to know when a request it sent has finished, so that a change waiting
 * behind it can follow instead of overlapping it.
 */
export function useSettledMutate<TData, TVariables, TError = Error>(
  mutateAsync: (variables: TVariables) => Promise<TData>,
) {
  return useCallback(
    (variables: TVariables, options?: SettledOptions<TData, TError>) => {
      mutateAsync(variables).then(
        (data) => options?.onSuccess?.(data),
        (error: TError) => options?.onError?.(error),
      );
    },
    [mutateAsync],
  );
}
