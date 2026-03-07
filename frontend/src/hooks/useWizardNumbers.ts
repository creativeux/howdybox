import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type {
  AvailableNumbersResponse,
  BillingType,
  LocationsResponse,
  PurchaseNumberResponse,
  RateCentersResponse,
} from "../types/wizard";
import { WIZARD_STATUS_KEY } from "./useWizard";

export function useWizardNumbers() {
  const queryClient = useQueryClient();
  const [country, setCountry] = useState<"US" | "CA">("US");
  const [location, setLocation] = useState("");
  const [rateCenter, setRateCenter] = useState("");

  const locationsQuery = useQuery({
    queryKey: ["wizard", "locations", country],
    queryFn: () =>
      apiFetch<LocationsResponse>(
        `/api/v1/wizard/locations?country=${country}`,
      ),
  });

  const rateCentersQuery = useQuery({
    queryKey: ["wizard", "rateCenters", country, location],
    queryFn: () =>
      apiFetch<RateCentersResponse>(
        `/api/v1/wizard/rate-centers?country=${country}&location=${location}`,
      ),
    enabled: !!location,
  });

  const numbersQuery = useQuery({
    queryKey: ["wizard", "numbers", country, location, rateCenter],
    queryFn: () =>
      apiFetch<AvailableNumbersResponse>(
        `/api/v1/wizard/available-numbers?country=${country}&location=${location}&rate_center=${rateCenter}`,
      ),
    enabled: !!rateCenter,
  });

  const purchaseMutation = useMutation({
    mutationFn: ({
      did,
      billingType,
      friendlyName,
    }: {
      did: string;
      billingType: BillingType;
      friendlyName?: string;
    }) =>
      apiFetch<PurchaseNumberResponse>("/api/v1/wizard/purchase-number", {
        method: "POST",
        body: JSON.stringify({
          did,
          billing_type: billingType,
          friendly_name: friendlyName ?? "",
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
  });

  return {
    country,
    setCountry: (c: "US" | "CA") => {
      setCountry(c);
      setLocation("");
      setRateCenter("");
    },
    locations: locationsQuery.data?.locations ?? [],
    isLoadingLocations: locationsQuery.isLoading,
    location,
    setLocation: (loc: string) => {
      setLocation(loc);
      setRateCenter("");
    },
    rateCenters: rateCentersQuery.data?.rate_centers ?? [],
    isLoadingRateCenters: rateCentersQuery.isLoading,
    rateCenter,
    setRateCenter,
    numbers: numbersQuery.data?.numbers ?? [],
    isLoadingNumbers: numbersQuery.isLoading,
    purchaseNumber: purchaseMutation.mutateAsync,
    isPurchasing: purchaseMutation.isPending,
    purchaseResult: purchaseMutation.data,
    purchaseError: purchaseMutation.error,
    resetPurchase: purchaseMutation.reset,
  };
}
