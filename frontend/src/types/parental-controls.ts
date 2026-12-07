// TODO: Replace with orval-generated types once OpenAPI spec is regenerated

export interface ContactResponse {
  id: string;
  phone_number: string;
  display_name: string;
  emergency: boolean;
  created_at: string;
}

export interface ScheduleResponse {
  schedule_type: "weekday" | "weekend";
  active_start: string;
  active_end: string;
}

export interface ControlsStatusResponse {
  did: string;
  enabled: boolean;
  lock_international: boolean;
  voicemail_id: string;
  after_hours_action: "voicemail" | "busy";
  allow_all_callers: boolean;
  timezone: string;
  contacts: ContactResponse[];
  schedules: ScheduleResponse[];
}

export interface TimezoneOption {
  id: string;
  label: string;
}

export interface ContactListResponse {
  contacts: ContactResponse[];
  total: number;
}

export interface EnableControlsRequest {
  voicemail_id?: string;
  timezone?: string;
}

export interface AddContactRequest {
  phone_number: string;
  display_name: string;
  emergency?: boolean;
}

export interface ScheduleInput {
  schedule_type: "weekday" | "weekend";
  active_start: string;
  active_end: string;
}

export type { DIDOption } from "../api/generated/models";

export interface VoicemailOption {
  mailbox: string;
  name: string;
}
