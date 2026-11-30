import { useContext } from "react";
import { EditionContext } from "../contexts/edition-context-value";

/** The deployment's edition. Components use this, never `useEdition`. */
export function useEditionContext() {
  const ctx = useContext(EditionContext);
  if (!ctx) {
    throw new Error("useEditionContext must be used within an EditionProvider");
  }
  return ctx;
}
