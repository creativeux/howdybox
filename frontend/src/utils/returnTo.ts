const STORAGE_KEY = "howdybox.returnTo";

/**
 * The page to go to after signing in: `next` if it is a path on this site,
 * otherwise Home. Anything that could leave the site ("//host", "/\\host",
 * "https://…") or loop back to sign-in is refused.
 */
export function safeReturnTo(next: string | null | undefined): string {
  if (!next || !next.startsWith("/")) return "/";
  if (next.startsWith("//") || next.startsWith("/\\")) return "/";
  if (/^\/(login|register|auth)(\/|\?|$)/.test(next)) return "/";
  return next;
}

/** The sign-in address that comes back to `path` afterwards. */
export function loginPathFor(path: string): string {
  const target = safeReturnTo(path);
  return target === "/"
    ? "/login"
    : `/login?next=${encodeURIComponent(target)}`;
}

/** Keep the page across a sign-in that leaves the site (Google, Facebook). */
export function rememberReturnTo(next: string): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, safeReturnTo(next));
  } catch {
    // Storage unavailable: the person lands on Home instead.
  }
}

/** The page kept by `rememberReturnTo`, once; Home if there is none. */
export function takeReturnTo(): string {
  try {
    const next = sessionStorage.getItem(STORAGE_KEY);
    sessionStorage.removeItem(STORAGE_KEY);
    return safeReturnTo(next);
  } catch {
    return "/";
  }
}
