import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { EditionResponse } from "../api/generated/models";

export const EDITION_QUERY_KEY = ["meta", "edition"] as const;
export const EDITION_URL = "/api/v1/meta/edition";
/** A hanging edition request must not hold the UI: give up and fall back. */
export const EDITION_TIMEOUT_MS = 3_000;

function fetchEdition(): Promise<EditionResponse> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), EDITION_TIMEOUT_MS);
  return apiFetch<EditionResponse>(EDITION_URL, {
    signal: controller.signal,
  }).finally(() => clearTimeout(timer));
}

/**
 * The deployment's edition (server state). Fixed for the server's lifetime,
 * so it is fetched once per page load and never refetched. No retry and a
 * short timeout: on any failure `EditionProvider` falls back to the
 * self-host defaults at once.
 *
 * Consumed by `EditionProvider` only; components read `useEditionContext()`.
 */
export function useEdition() {
  return useQuery({
    queryKey: EDITION_QUERY_KEY,
    queryFn: fetchEdition,
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
  });
}
