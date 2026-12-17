// TODO(orval): Replace with generated types once OpenAPI spec is regenerated

export type WizardPath = "full" | "has_hardware";

export type WizardStep =
  | "welcome"
  | "account_connection"
  | "hardware_guide"
  | "did_purchase"
  | "sub_account"
  | "ata_config"
  | "e911_setup"
  | "test_call"
  | "complete";

export type BillingType = "per_minute" | "flat";

export type PhoneStatus = "provisioning" | "active" | "error";

export interface WizardStatus {
  session_id: string;
  path: WizardPath;
  current_step: WizardStep;
  phone_id: string | null;
  step_data: Record<string, unknown>;
  account_connected: boolean;
  account_username: string | null;
  existing_phones: string[];
}

export interface AccountConnectionResponse {
  connected: boolean;
  balance: string;
  low_balance_warning: boolean;
  server_ip: string;
}

export interface LocationOption {
  value: string;
  label: string;
}

export interface LocationsResponse {
  country: string;
  locations: LocationOption[];
}

export interface RateCenterOption {
  value: string;
  label: string;
}

export interface RateCentersResponse {
  rate_centers: RateCenterOption[];
}

export interface AvailableNumber {
  did: string;
  display_number: string;
  rate_center: string;
  per_minute_monthly: string;
  per_minute_rate: string;
  flat_monthly: string;
  flat_rate: string;
  setup_fee: string;
  sms_capable: boolean;
}

export interface AvailableNumbersResponse {
  numbers: AvailableNumber[];
  total: number;
}

/** Where a number order stands whose answer has not come yet. */
export interface NumberOrderResponse {
  state: "none" | "confirming" | "bought";
}

export interface PurchaseNumberResponse {
  did: string;
  display_number: string;
  monthly_cost: string;
  billing_type: BillingType;
  phone_id: string;
  /** True when an earlier unconfirmed order's number was recorded instead of
   * the number just requested; `did` is the adopted number. */
  adopted_earlier_order?: boolean;
}

export interface ServerOption {
  hostname: string;
  name: string;
  pop: string;
  country: string;
  recommended: boolean;
}

export interface ServersResponse {
  servers: ServerOption[];
  default_server: string;
}

export interface SubAccountResponse {
  /** All null where the deployment manages line credentials. */
  sub_account_name: string | null;
  sip_username: string | null;
  sip_password: string | null;
  pop_server: string | null;
}

export interface ATAConfigResponse {
  primary_sip_server: string;
  sip_user_id: string;
  authenticate_id: string;
  authenticate_password: string;
  nat_traversal: string;
  stun_server: string;
  use_random_sip_port: boolean;
  use_random_rtp_port: boolean;
}

export interface E911AddressType {
  code: string;
  label: string;
}

export interface E911AddressTypesResponse {
  address_types: E911AddressType[];
}

export interface E911ConfigResponse {
  configured: boolean;
  did: string;
  address_summary: string;
}

export interface RegistrationStatusResponse {
  registered: boolean;
  server: string | null;
  register_ip: string | null;
}

export interface WizardCompleteResponse {
  phone_id: string;
  did: string;
  display_number: string;
  friendly_name: string;
  /** Null where the deployment manages line credentials. */
  pop_server: string | null;
  e911_configured: boolean;
  status: PhoneStatus;
}
