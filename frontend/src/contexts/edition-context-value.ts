import { createContext } from "react";
import type { EditionResponse } from "../api/generated/models";

export const BYO_CREDENTIALS_STRATEGY = "byo_credentials";

/**
 * What the UI assumes when the edition endpoint cannot be reached: a plain
 * self-hosted deployment (BYO credentials, dedicated provider account, no
 * extension features). Self-host behaviour never depends on the endpoint.
 */
export const SELF_HOSTED_EDITION: EditionResponse = {
  edition: "self_hosted",
  provisioning_strategy: BYO_CREDENTIALS_STRATEGY,
  provider_tenancy: "dedicated",
  features: [],
};

export interface EditionContextValue {
  /** The served edition, or the provider's fallback while loading / on error. */
  edition: EditionResponse;
  /** True until the first response (or failure) arrives. */
  isLoading: boolean;
  /** True when the endpoint failed and `edition` is the provider's fallback. */
  isFallback: boolean;
  /** Ask for the edition again after a failure. */
  retry: () => void;
  /** Deny-by-default: only slugs the server lists are on. */
  hasFeature: (slug: string) => boolean;
  /**
   * The surfaces that need a dedicated provider account (whole-account
   * snapshot, provider-portal instructions) are shown. False while loading
   * and under shared tenancy; decided on `provider_tenancy`, never the
   * strategy slug.
   */
  isDedicatedTenancy: boolean;
  /**
   * The deployment sets adapters up itself, so the line's username, password
   * and server are never sent here: do not ask for them or offer them.
   */
  lineCredentialsManaged: boolean;
}

export const EditionContext = createContext<EditionContextValue | null>(null);

/** Build a context value from a known edition (provider and tests). */
export function editionContextValue(
  edition: EditionResponse,
  {
    isLoading = false,
    isFallback = false,
    retry = () => {},
  }: { isLoading?: boolean; isFallback?: boolean; retry?: () => void } = {},
): EditionContextValue {
  return {
    edition,
    isLoading,
    isFallback,
    retry,
    hasFeature: (slug) => edition.features.includes(slug),
    isDedicatedTenancy: !isLoading && edition.provider_tenancy === "dedicated",
    lineCredentialsManaged: edition.line_credentials_managed === true,
  };
}
