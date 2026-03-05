export interface RemediationResult {
  action: string;
  success: boolean;
  previous_value: string;
  new_value: string;
  detail: string;
}

export interface RegistrationIntervalStatus {
  current_value: string;
  needs_fix: boolean;
}
