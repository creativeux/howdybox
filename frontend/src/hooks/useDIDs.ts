import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { DIDOption } from "../types/parental-controls";

export function useDIDs() {
  return useQuery({
    queryKey: ["account", "dids"],
    queryFn: () => apiFetch<DIDOption[]>("/api/v1/account/dids"),
  });
}
