import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

/** The `token` in a fragment such as `#token=…`; null when there is none. */
export function tokenFromHash(hash: string | undefined): string | null {
  const token = new URLSearchParams((hash ?? "").replace(/^#/, "")).get(
    "token",
  );
  return token && token.trim() ? token.trim() : null;
}

/**
 * The one-time token a link carries in its fragment (`#token=…`, which the
 * browser never sends to a server). Read once, then removed from the address
 * bar and the history entry so it isn't left behind on this device.
 */
export function useFragmentToken(): string | null {
  const { hash } = useLocation();
  const [token] = useState(() => tokenFromHash(hash));
  useEffect(() => {
    if (tokenFromHash(window.location.hash) === null) return;
    window.history.replaceState(
      window.history.state,
      "",
      window.location.pathname + window.location.search,
    );
  }, []);
  return token;
}
