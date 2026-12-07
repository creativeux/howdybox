import { useCallback, useEffect, useMemo, type ReactNode } from "react";
import type { EditionResponse } from "../api/generated/models";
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
 * router. If the edition endpoint fails, `fallback` applies and the edition
 * is asked for again every few seconds, or when a screen calls `retry`.
 *
 * `fallback` defaults to the self-host edition, so a self-hosted UI never
 * depends on the endpoint. A shell built for another kind of deployment
 * passes its own, so that a failed request never shows its households what
 * only a self-hosted one should see.
 */
export function EditionProvider({
  children,
  fallback = SELF_HOSTED_EDITION,
}: {
  children: ReactNode;
  /**
   * The edition to assume while loading and when the endpoint fails. Pass a
   * constant, not an object built during render: a new object on every
   * render re-renders every consumer.
   */
  fallback?: EditionResponse;
}) {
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
      editionContextValue(data ?? fallback, {
        isLoading,
        isFallback: failed,
        retry,
      }),
    [data, fallback, isLoading, failed, retry],
  );

  return (
    <EditionContext.Provider value={value}>{children}</EditionContext.Provider>
  );
}
