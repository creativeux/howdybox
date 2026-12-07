/**
 * What to call a phone: the household's own name for it, else the carrier's
 * note for the number, else a plain default.
 */
export function phoneName(phone: {
  friendly_name?: string;
  description?: string;
}): string {
  return phone.friendly_name || phone.description || "Your phone";
}

export function formatPhoneNumber(raw: string): string {
  // VoIP.ms caller ids arrive in SIP form: "Display Name" <number>. Prefer the
  // bracketed number — the display name may itself contain digits, which naive
  // stripping would concatenate into a garbage length.
  const bracket = raw.match(/<([^>]*)>/);
  const digits = (bracket ? bracket[1] : raw).replace(/\D/g, "");

  // North American: 10 digits or 11 starting with 1. The country code is
  // left off: every number the app handles is in the same country.
  if (digits.length === 10) {
    const area = digits.slice(0, 3);
    const prefix = digits.slice(3, 6);
    const line = digits.slice(6);
    return `(${area}) ${prefix}-${line}`;
  }

  if (digits.length === 11 && digits.startsWith("1")) {
    const area = digits.slice(1, 4);
    const prefix = digits.slice(4, 7);
    const line = digits.slice(7);
    return `(${area}) ${prefix}-${line}`;
  }

  // Pass through anything else as-is
  return raw;
}
