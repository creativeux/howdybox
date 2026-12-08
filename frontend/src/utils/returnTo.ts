const STORAGE_KEY = "howdybox.returnTo";

/**
 * The page to go to after signing in: `next` if it is a page on this site,
 * otherwise Home. The value is parsed the way the browser will parse it
 * (which drops tabs and newlines, and reads "\\" as "/"), so nothing that
 * lands on another origin, or back on the sign-in and password-reset pages,
 * gets through.
 */
export function safeReturnTo(next: string | null | undefined): string {
  if (!next || !next.startsWith("/")) return "/";
  let url: URL;
  try {
    url = new URL(next, window.location.origin);
  } catch {
    return "/";
  }
  if (url.origin !== window.location.origin) return "/";
  if (
    /^\/(login|register|auth|forgot-password|reset-password|confirm-email)(\/|$)/.test(
      url.pathname,
    )
  )
    return "/";
  return url.pathname + url.search + url.hash;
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
