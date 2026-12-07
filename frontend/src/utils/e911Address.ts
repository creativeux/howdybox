/**
 * The rules a 911 address must meet, and how a refusal for breaking one is
 * worded. The rules mirror the API's (`ConfigureE911Request`), so the form
 * catches what the server would turn away.
 */

/** Exactly two letters. */
export const STATE_PATTERN = "[A-Za-z]{2}";
/** A digit, then two to nine digits or hyphens: 80202 or 80202-1234. */
export const ZIP_PATTERN = "[0-9][0-9\\-]{2,9}";
/** Something before the @, and a domain with a dot in it. */
export const EMAIL_PATTERN = "[^\\s@]+@[^\\s@.]+(\\.[^\\s@.]+)+";

const whole = (pattern: string) => new RegExp(`^(?:${pattern})$`);
const STATE = whole(STATE_PATTERN);
const ZIP = whole(ZIP_PATTERN);
const EMAIL = whole(EMAIL_PATTERN);

/** The form's fields, as the person filling it in sees them. */
export type E911FormField =
  | "firstName"
  | "lastName"
  | "email"
  | "street_number"
  | "street_name"
  | "address_type"
  | "city"
  | "state"
  | "zip_code";

export type E911FormValues = Record<
  Exclude<E911FormField, "address_type">,
  string
>;

/**
 * What is wrong with each field, in the order the form shows them. Values are
 * judged as they will be sent: with the space around them removed.
 */
export function e911FieldErrors(
  values: E911FormValues,
): Partial<Record<E911FormField, string>> {
  const v = Object.fromEntries(
    Object.entries(values).map(([key, value]) => [key, value.trim()]),
  ) as E911FormValues;
  const errors: Partial<Record<E911FormField, string>> = {};
  if (!v.firstName) errors.firstName = "Enter a first name.";
  if (!v.lastName) errors.lastName = "Enter a last name.";
  if (!EMAIL.test(v.email) || v.email.length > 254) {
    errors.email = "Enter an email address, such as name@example.com.";
  }
  if (!v.street_number) errors.street_number = "Enter the street number.";
  if (!v.street_name) errors.street_name = "Enter the street name.";
  if (!v.city) errors.city = "Enter the city.";
  if (!STATE.test(v.state)) {
    errors.state = "Use the two-letter state, such as CO.";
  }
  if (!ZIP.test(v.zip_code)) {
    errors.zip_code = "Enter a ZIP code, such as 80202 or 80202-1234.";
  }
  return errors;
}

/** How each field the API can name is called in a sentence. */
const API_FIELD_NAMES: Record<string, string> = {
  full_name: "the name",
  email: "the email",
  street_number: "the street number",
  street_name: "the street name",
  address_number: "the apartment, suite or unit",
  address_type: "the kind of unit",
  city: "the city",
  state: "the state",
  zip_code: "the ZIP code",
};

const CHECK_THE_ADDRESS = "Check the address and try again.";

/**
 * One plain sentence for the API's answer to a request that broke a field
 * rule ("Check the state and the email."), or null when `detail` is not that
 * kind of answer. `detail` is a failed request's structured detail: for a
 * field-rule refusal, a list with one entry per field.
 */
export function e911ValidationSentence(detail: unknown): string | null {
  if (!Array.isArray(detail)) return null;
  const names: string[] = [];
  for (const item of detail) {
    const loc: unknown =
      item && typeof item === "object"
        ? (item as Record<string, unknown>).loc
        : undefined;
    const field = Array.isArray(loc) ? loc[loc.length - 1] : undefined;
    const name = typeof field === "string" ? API_FIELD_NAMES[field] : undefined;
    if (name && !names.includes(name)) names.push(name);
  }
  if (names.length === 0) return CHECK_THE_ADDRESS;
  const last = names.pop();
  return names.length
    ? `Check ${names.join(", ")} and ${last}.`
    : `Check ${last}.`;
}
