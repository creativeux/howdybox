import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { CallLogResponse } from "../api/generated/models";

export type { CallRecord, CallLogResponse } from "../api/generated/models";

export interface UseCallLogParams {
  dateFrom?: string;
  dateTo?: string;
  disposition?: string;
  reason?: string;
  did?: string;
  /**
   * The phone's IANA timezone. When given, `dateFrom`, `dateTo` and the
   * default range (the last week) are calendar days in that zone, not UTC.
   */
  timezone?: string;
}

export function useCallLog(params: UseCallLogParams = {}, enabled = true) {
  const searchParams = new URLSearchParams();
  if (params.dateFrom) searchParams.set("date_from", params.dateFrom);
  if (params.dateTo) searchParams.set("date_to", params.dateTo);
  if (params.disposition) searchParams.set("disposition", params.disposition);
  if (params.reason) searchParams.set("reason", params.reason);
  if (params.did) searchParams.set("did", params.did);
  if (params.timezone) searchParams.set("timezone", params.timezone);

  const queryString = searchParams.toString();

  return useQuery({
    queryKey: [
      "callLog",
      params.dateFrom,
      params.dateTo,
      params.disposition,
      params.reason,
      params.did,
      params.timezone,
    ],
    queryFn: () => apiFetch<CallLogResponse>(`/api/calls?${queryString}`),
    staleTime: 60_000,
    enabled,
  });
}
