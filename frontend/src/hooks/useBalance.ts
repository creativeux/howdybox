import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { AccountBalance } from "../api/generated/models";

export function useBalance() {
  return useQuery({
    queryKey: ["balance"],
    queryFn: () => apiFetch<AccountBalance>("/api/balance"),
    refetchInterval: 60_000,
  });
}
