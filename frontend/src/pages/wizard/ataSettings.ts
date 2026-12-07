import type { ATAConfigResponse } from "../../types/wizard";

export interface ATASetting {
  label: string;
  value: string;
}

/**
 * The adapter settings, labelled exactly as the adapter's own settings page
 * labels them so they can be matched field for field.
 */
export function ataSettings(config: ATAConfigResponse): ATASetting[] {
  return [
    { label: "Primary SIP Server", value: config.primary_sip_server },
    { label: "SIP User ID", value: config.sip_user_id },
    { label: "Authenticate ID", value: config.authenticate_id },
    { label: "Authenticate Password", value: config.authenticate_password },
    { label: "NAT Traversal", value: config.nat_traversal },
    { label: "STUN Server", value: config.stun_server },
    {
      label: "Use Random SIP Port",
      value: config.use_random_sip_port ? "Yes" : "No",
    },
    {
      label: "Use Random RTP Port",
      value: config.use_random_rtp_port ? "Yes" : "No",
    },
  ];
}
