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

/** Where to start looking for numbers: a state (or province) and a city. */
export interface NumberArea {
  location: string;
  city: string;
}

/** `initialArea` is a starting point in the US; the person can change it. */
export function useWizardNumbers(initialArea?: NumberArea) {
  const queryClient = useQueryClient();
  const [country, setCountry] = useState<"US" | "CA">("US");
  const [location, setLocation] = useState(initialArea?.location ?? "");
  // Null until one is picked: the initial city, if it is listed, until then.
  const [pickedRateCenter, setRateCenter] = useState<string | null>(null);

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

  const startsHere = country === "US" && location === initialArea?.location;
  const initialCity = startsHere ? initialArea.city.trim().toLowerCase() : "";
  const rateCenter =
    pickedRateCenter ??
    (initialCity
      ? rateCentersQuery.data?.rate_centers.find(
          (rc) => rc.label.trim().toLowerCase() === initialCity,
        )?.value
      : undefined) ??
    "";

  // Whether the starting city is listed is not known yet.
  const isFindingArea =
    initialCity !== "" &&
    pickedRateCenter === null &&
    rateCentersQuery.isLoading;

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
    isFindingArea,
    numbers: numbersQuery.data?.numbers ?? [],
    isLoadingNumbers: numbersQuery.isLoading,
    purchaseNumber: purchaseMutation.mutateAsync,
    isPurchasing: purchaseMutation.isPending,
    purchaseResult: purchaseMutation.data,
    purchaseError: purchaseMutation.error,
    resetPurchase: purchaseMutation.reset,
  };
}
