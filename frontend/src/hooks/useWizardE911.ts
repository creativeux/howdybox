import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  E911AddressTypesResponse,
  E911ConfigResponse,
  WizardStatus,
} from "../types/wizard";
import type { E911AddressInput } from "../components/E911AddressForm";
import { e911FailureMessage } from "./usePhoneSettings";
import { WIZARD_STATUS_KEY } from "./useWizard";

export function useWizardE911() {
  const queryClient = useQueryClient();

  const addressTypesQuery = useQuery({
    queryKey: ["wizard", "e911-address-types"],
    queryFn: () =>
      apiFetch<E911AddressTypesResponse>("/api/v1/wizard/e911-address-types"),
  });

  const configureMutation = useMutation({
    mutationFn: (address: E911AddressInput) =>
      apiFetch<E911ConfigResponse>("/api/v1/wizard/configure-e911", {
        method: "POST",
        body: JSON.stringify(address),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
  });

  const skipMutation = useMutation({
    mutationFn: () =>
      apiFetch<WizardStatus>("/api/v1/wizard/skip-e911", {
        method: "POST",
        body: JSON.stringify({ acknowledged: true }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(WIZARD_STATUS_KEY, data);
    },
  });

  return {
    addressTypes: addressTypesQuery.data?.address_types ?? [],
    isLoadingAddressTypes: addressTypesQuery.isLoading,
    addressTypesFailed: addressTypesQuery.isError,
    retryAddressTypes: () => void addressTypesQuery.refetch(),
    configureE911: configureMutation.mutateAsync,
    isConfiguring: configureMutation.isPending,
    configResult: configureMutation.data,
    configError: configureMutation.error,
    /** What to tell the person about a failed save. */
    configErrorMessage: configureMutation.isError
      ? e911FailureMessage(configureMutation.error)
      : "",
    resetConfig: configureMutation.reset,
    skipE911: skipMutation.mutateAsync,
    isSkipping: skipMutation.isPending,
  };
}
