import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { CallLogResponse } from "../api/generated/models";

export type { CallRecord, CallLogResponse } from "../api/generated/models";

export interface UseCallLogParams {
  dateFrom?: string;
  dateTo?: string;
  timezone?: number;
  disposition?: string;
  did?: string;
}

function getTimezoneOffset(): number {
  return Math.round(-(new Date().getTimezoneOffset() / 60));
}

export function useCallLog(params: UseCallLogParams = {}) {
  const tz = params.timezone ?? getTimezoneOffset();

  const searchParams = new URLSearchParams();
  if (params.dateFrom) searchParams.set("date_from", params.dateFrom);
  if (params.dateTo) searchParams.set("date_to", params.dateTo);
  searchParams.set("timezone", String(tz));
  if (params.disposition) searchParams.set("disposition", params.disposition);
  if (params.did) searchParams.set("did", params.did);

  const queryString = searchParams.toString();

  return useQuery({
    queryKey: [
      "callLog",
      params.dateFrom,
      params.dateTo,
      tz,
      params.disposition,
      params.did,
    ],
    queryFn: () => apiFetch<CallLogResponse>(`/api/calls?${queryString}`),
    staleTime: 60_000,
  });
}
