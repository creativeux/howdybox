import { useQuery } from "@tanstack/react-query";
import { fetchAuthConfig } from "../api/auth";

export function useAuthConfig() {
  return useQuery({
    queryKey: ["authConfig"],
    queryFn: fetchAuthConfig,
    staleTime: 5 * 60 * 1000,
  });
}
