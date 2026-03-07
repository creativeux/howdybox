// TODO(orval): Replace with generated types from pnpm run generate-api

export type RoutingMode =
  | "direct"
  | "time_conditioned"
  | "filtered_only"
  | "unreachable";

export interface ScheduleSummary {
  schedule_type: "weekday" | "weekend";
  active_start: string;
  active_end: string;
}

export interface ParentalControlsSummary {
  enabled: boolean;
  allow_all_callers: boolean;
  contact_count: number;
  schedules: ScheduleSummary[];
  after_hours_action: "voicemail" | "busy";
  in_active_window: boolean;
}
