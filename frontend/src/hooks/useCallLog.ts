import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

export interface CallRecord {
  id: string;
  date: string;
  direction: "incoming" | "outgoing";
  phone_number: string;
  caller_id: string;
  contact_name: string | null;
  disposition: "answered" | "missed" | "busy" | "failed";
  duration_seconds: number;
  duration_display: string;
}

export interface TopCaller {
  phone_number: string;
  contact_name: string | null;
  call_count: number;
}

export interface CallStats {
  total_calls: number;
  incoming_calls: number;
  outgoing_calls: number;
  missed_calls: number;
  total_talk_seconds: number;
  total_talk_display: string;
  top_callers: TopCaller[];
}

export interface CallLogResponse {
  calls: CallRecord[];
  total: number;
  stats: CallStats;
}

export interface UseCallLogParams {
  dateFrom?: string;
  dateTo?: string;
  timezone?: number;
  disposition?: string;
}

function getTimezoneOffset(): number {
  return -(new Date().getTimezoneOffset() / 60);
}

export function useCallLog(params: UseCallLogParams = {}) {
  const tz = params.timezone ?? getTimezoneOffset();

  const searchParams = new URLSearchParams();
  if (params.dateFrom) searchParams.set("date_from", params.dateFrom);
  if (params.dateTo) searchParams.set("date_to", params.dateTo);
  searchParams.set("timezone", String(tz));
  if (params.disposition) searchParams.set("disposition", params.disposition);

  const queryString = searchParams.toString();

  return useQuery({
    queryKey: [
      "callLog",
      params.dateFrom,
      params.dateTo,
      tz,
      params.disposition,
    ],
    queryFn: () => apiFetch<CallLogResponse>(`/api/calls?${queryString}`),
    staleTime: 60_000,
  });
}
