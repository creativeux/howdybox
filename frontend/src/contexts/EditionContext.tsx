import { useCallback, useEffect, useMemo, type ReactNode } from "react";
import { useEdition } from "../hooks/useEdition";
import {
  EditionContext,
  SELF_HOSTED_EDITION,
  editionContextValue,
} from "./edition-context-value";

export type { EditionContextValue } from "./edition-context-value";
export {
  BYO_CREDENTIALS_STRATEGY,
  EditionContext,
  SELF_HOSTED_EDITION,
} from "./edition-context-value";

/** After a failure the edition is asked for again, this often. */
export const EDITION_RETRY_MS = 15_000;

/**
 * Supplies the deployment's edition to the tree. Mount once, above the
 * router. If the edition endpoint fails, the self-host defaults apply (the
 * documented standard: a self-hosted UI never depends on the endpoint) and
 * the edition is asked for again every few seconds, or when a screen calls
 * `retry`.
 */
export function EditionProvider({ children }: { children: ReactNode }) {
  const { data, isLoading, isError, isFetching, refetch } = useEdition();
  const failed = !data && isError;

  const retry = useCallback(() => {
    void refetch();
  }, [refetch]);

  useEffect(() => {
    if (!failed || isFetching) return;
    const timer = setTimeout(retry, EDITION_RETRY_MS);
    return () => clearTimeout(timer);
  }, [failed, isFetching, retry]);

  const value = useMemo(
    () =>
      editionContextValue(data ?? SELF_HOSTED_EDITION, {
        isLoading,
        isFallback: failed,
        retry,
      }),
    [data, isLoading, failed, retry],
  );

  return (
    <EditionContext.Provider value={value}>{children}</EditionContext.Provider>
  );
}
