import type { ReactNode } from "react";
import type { EditionResponse } from "../api/generated/models";
import {
  EditionContext,
  SELF_HOSTED_EDITION,
  editionContextValue,
} from "../contexts/edition-context-value";

/**
 * Test wiring: supplies a fixed edition (self-host by default) without
 * fetching. Usage: wrap a render in `<TestEditionProvider>`.
 */
export function TestEditionProvider({
  children,
  edition = {},
  isLoading = false,
}: {
  children: ReactNode;
  edition?: Partial<EditionResponse>;
  isLoading?: boolean;
}) {
  return (
    <EditionContext.Provider
      value={editionContextValue(
        { ...SELF_HOSTED_EDITION, ...edition },
        { isLoading },
      )}
    >
      {children}
    </EditionContext.Provider>
  );
}
