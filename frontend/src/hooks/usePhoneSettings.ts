import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";
import type {
  ATAConfigResponse,
  E911AddressTypesResponse,
  E911StatusResponse,
} from "../api/generated/models";
import type { E911AddressInput } from "../components/E911AddressForm";
import { e911ValidationSentence } from "../utils/e911Address";

/**
 * Words for a failed 911 save. A request that broke a field rule gets one
 * plain sentence naming the fields, never the server's raw list.
 */
export function e911FailureMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) {
    const sentence = e911ValidationSentence(error.detail);
    if (sentence) return sentence;
  }
  return error instanceof Error && error.message
    ? error.message
    : "Check the address and try again.";
}

/** Give a phone a name of the household's own. Blank clears it. */
export function useRenamePhone(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: (friendlyName) =>
      apiFetch<void>(`/api/v1/phones/${did}`, {
        method: "PATCH",
        body: JSON.stringify({ friendly_name: friendlyName }),
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["account", "dids"] }),
  });
  return {
    rename: mutation.mutate,
    isPending: mutation.isPending,
    isError: mutation.isError,
    reset: mutation.reset,
  };
}

/**
 * The values a phone's adapter needs, including its line password. Fetched
 * only when asked for and never kept: it is a credential.
 */
export function useAdapterSettings(did: string | undefined, enabled: boolean) {
  const queryClient = useQueryClient();
  const queryKey = ["phones", did, "adapter-settings"];
  const query = useQuery({
    queryKey,
    queryFn: () =>
      apiFetch<ATAConfigResponse>(`/api/v1/phones/${did}/adapter-settings`),
    enabled: enabled && !!did,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  return {
    data: query.data,
    isLoading: query.isLoading,
    /** The phone has no stored settings (it was not set up here). */
    notStored: query.error instanceof ApiError && query.error.status === 404,
    /** The settings could not be fetched; nothing is known about them. */
    failed: query.isError,
    retry: () => void query.refetch(),
    /** Drop the password from memory. A paused query would keep it. */
    forget: () => queryClient.removeQueries({ queryKey }),
  };
}

/**
 * The phone's 911 address, read from the carrier. Not kept after the screen
 * closes: it is a home address.
 */
export function useE911Address(did: string | undefined) {
  return useQuery({
    queryKey: ["phones", did, "e911"],
    queryFn: () => apiFetch<E911StatusResponse>(`/api/v1/phones/${did}/e911`),
    enabled: !!did,
    retry: false,
    gcTime: 0,
  });
}

/** The kinds of address the carrier accepts (house, apartment, …). */
export function useE911AddressTypes(enabled: boolean) {
  return useQuery({
    queryKey: ["wizard", "e911-address-types"],
    queryFn: () =>
      apiFetch<E911AddressTypesResponse>("/api/v1/wizard/e911-address-types"),
    enabled,
  });
}

/**
 * Whether a failed save is known not to have changed anything. The server
 * says so with a 4xx (the address was refused) or its own 502 (it was not
 * saved). A 502 without the server's own answer came from something in
 * between (the server may have dropped mid-save), so, like the server's
 * "could not confirm" answer or no answer at all, it leaves the outcome
 * unknown.
 */
function knownNotSaved(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  if (error.status < 500) return true;
  return error.status === 502 && error.detail !== undefined;
}

/** Set or replace the phone's 911 address. */
export function useSaveE911Address(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (address: E911AddressInput) =>
      apiFetch<E911StatusResponse>(`/api/v1/phones/${did}/e911`, {
        method: "PUT",
        body: JSON.stringify(address),
      }),
    onSuccess: (status) => {
      queryClient.setQueryData(["phones", did, "e911"], status);
      void queryClient.invalidateQueries({ queryKey: ["account", "dids"] });
    },
  });
  return {
    mutate: mutation.mutate,
    isPending: mutation.isPending,
    isError: mutation.isError,
    error: mutation.error,
    /** What to tell the person about a failed save. */
    errorMessage: mutation.isError ? e911FailureMessage(mutation.error) : "",
    /** The save failed in a way that does not say whether it went through. */
    outcomeUnknown: mutation.isError && !knownNotSaved(mutation.error),
  };
}
