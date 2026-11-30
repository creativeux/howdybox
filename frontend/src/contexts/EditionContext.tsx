import { useMemo, type ReactNode } from "react";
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

/**
 * Supplies the deployment's edition to the tree. Mount once, above the
 * router. If the edition endpoint fails, the self-host defaults apply.
 */
export function EditionProvider({ children }: { children: ReactNode }) {
  const { data, isLoading, isError } = useEdition();

  const value = useMemo(
    () =>
      editionContextValue(data ?? SELF_HOSTED_EDITION, {
        isLoading,
        isFallback: !data && isError,
      }),
    [data, isLoading, isError],
  );

  return (
    <EditionContext.Provider value={value}>{children}</EditionContext.Provider>
  );
}
