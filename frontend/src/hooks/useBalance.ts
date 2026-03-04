import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

export interface AccountBalance {
  current_balance: string;
  calls_in_progress: number;
  calls_total: number;
  time_played: string;
}

export function useBalance() {
  return useQuery({
    queryKey: ["balance"],
    queryFn: () => apiFetch<AccountBalance>("/api/balance"),
    refetchInterval: 60_000,
  });
}
