import { useState, type FormEvent, type ReactNode } from "react";
import type { E911AddressType } from "../api/generated/models";
import { SelectField } from "../pages/wizard/parts";
import {
  e911FieldErrors,
  EMAIL_PATTERN,
  STATE_PATTERN,
  ZIP_PATTERN,
  type E911FormField,
} from "../utils/e911Address";
import { Button, Field, Notice } from "./ui";

/**
 * What the form hands back: the shape the API takes for a 911 address. The
 * field lengths below mirror the API's limits (first and last name together
 * make the full name, which may be 100 characters).
 */
export interface E911AddressInput {
  full_name: string;
  street_number: string;
  street_name: string;
  address_number?: string;
  city: string;
  state: string;
  zip_code: string;
  email: string;
  /** The kind of unit; only sent when there is a unit number. */
  address_type?: string;
  country: string;
}

export interface E911AddressDefaults {
  firstName?: string;
  lastName?: string;
  email?: string;
  addressType?: string;
  street_number?: string;
  street_name?: string;
  address_number?: string;
  city?: string;
  state?: string;
  zip_code?: string;
}

interface E911AddressFormProps {
  addressTypes: E911AddressType[];
  loadingTypes?: boolean;
  /** The kinds of unit could not be loaded. */
  typesFailed?: boolean;
  /** Ask for the kinds of unit again. */
  onRetryTypes?: () => void;
  defaults?: E911AddressDefaults;
  busy?: boolean;
  submitLabel?: string;
  /** Shown above the buttons: the reason a save did not go through. */
  error?: ReactNode;
  onSubmit: (address: E911AddressInput) => void;
  onCancel?: () => void;
}

/**
 * The address a phone's 911 calls are sent to. Used when setting a phone up
 * and when changing the address later.
 */
export function E911AddressForm({
  addressTypes,
  loadingTypes = false,
  typesFailed = false,
  onRetryTypes,
  defaults = {},
  busy = false,
  submitLabel = "Save address",
  error,
  onSubmit,
  onCancel,
}: E911AddressFormProps) {
  const [firstName, setFirstName] = useState(defaults.firstName ?? "");
  const [lastName, setLastName] = useState(defaults.lastName ?? "");
  const [addressType, setAddressType] = useState<string | null>(null);
  // Field messages appear once the form has been sent, then follow edits.
  const [checked, setChecked] = useState(false);
  const [address, setAddress] = useState({
    street_number: defaults.street_number ?? "",
    street_name: defaults.street_name ?? "",
    address_number: defaults.address_number ?? "",
    city: defaults.city ?? "",
    state: defaults.state ?? "",
    zip_code: defaults.zip_code ?? "",
    email: defaults.email ?? "",
  });

  // The carrier reports the type on file by name or by code, so match either.
  const onFile = defaults.addressType?.trim().toLowerCase();
  const typeOnFile = onFile
    ? addressTypes.find(
        (t) =>
          t.code.toLowerCase() === onFile || t.label.toLowerCase() === onFile,
      )?.code
    : undefined;
  // Nothing is chosen for the person: a kind is preselected only when it is
  // the one on file. "Choose…" otherwise.
  const selectedType = addressType ?? typeOnFile ?? "";
  const hasUnit = address.address_number.trim() !== "";

  const errors: Partial<Record<E911FormField, string>> = checked
    ? e911FieldErrors({ firstName, lastName, ...address })
    : {};
  if (checked && hasUnit && !loadingTypes && !typesFailed && !selectedType) {
    errors.address_type = "Choose the kind of unit.";
  }

  function update(field: keyof typeof address, value: string) {
    setAddress((prev) => ({ ...prev, [field]: value }));
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setChecked(true);
    const trimmed = Object.fromEntries(
      Object.entries(address).map(([k, v]) => [k, v.trim()]),
    ) as typeof address;
    const problems = e911FieldErrors({
      firstName,
      lastName,
      ...trimmed,
    });
    // With a unit, its kind must be known: never send a unit without one.
    if (hasUnit && (loadingTypes || typesFailed || !selectedType)) return;
    if (Object.keys(problems).length > 0) return;
    const { address_number: unit, ...rest } = trimmed;
    onSubmit({
      full_name: `${firstName.trim()} ${lastName.trim()}`,
      ...rest,
      state: rest.state.toUpperCase(),
      // The carrier's types are kinds of unit, so a house has neither.
      ...(unit ? { address_number: unit, address_type: selectedType } : {}),
      country: "US",
    });
  }

  const pair = { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 };

  return (
    // The fields carry their own messages, so the browser's are not used.
    <form onSubmit={handleSubmit} className="fa-stack" noValidate>
      <div style={pair}>
        <Field
          label="First name"
          maxLength={49}
          autoComplete="given-name"
          value={firstName}
          onChange={(e) => setFirstName(e.target.value)}
          error={errors.firstName}
          required
        />
        <Field
          label="Last name"
          maxLength={49}
          autoComplete="family-name"
          value={lastName}
          onChange={(e) => setLastName(e.target.value)}
          error={errors.lastName}
          required
        />
      </div>

      <Field
        label="Email"
        maxLength={254}
        type="email"
        autoComplete="email"
        pattern={EMAIL_PATTERN}
        value={address.email}
        onChange={(e) => update("email", e.target.value)}
        error={errors.email}
        required
      />

      <div style={{ ...pair, gridTemplateColumns: "1fr 2fr" }}>
        <Field
          label="Street number"
          maxLength={20}
          value={address.street_number}
          onChange={(e) => update("street_number", e.target.value)}
          error={errors.street_number}
          required
        />
        <Field
          label="Street name"
          maxLength={100}
          value={address.street_name}
          onChange={(e) => update("street_name", e.target.value)}
          error={errors.street_name}
          required
        />
      </div>

      <Field
        label="Apartment, suite or unit"
        maxLength={20}
        value={address.address_number}
        onChange={(e) => update("address_number", e.target.value)}
        help="Leave blank for a house."
      />

      {hasUnit &&
        (typesFailed ? (
          <Notice
            tone="danger"
            title="We couldn't load the kinds of unit."
            action={
              onRetryTypes && <Button onClick={onRetryTypes}>Try again</Button>
            }
          >
            An address with an apartment, suite or unit needs one before it can
            be saved.
          </Notice>
        ) : (
          <SelectField
            label="Kind of unit"
            value={selectedType}
            onChange={(e) => setAddressType(e.target.value)}
            disabled={loadingTypes}
            aria-invalid={errors.address_type ? true : undefined}
            help={
              loadingTypes ? "Loading the kinds of unit…" : errors.address_type
            }
            required
          >
            <option value="" disabled>
              Choose…
            </option>
            {addressTypes.map((t) => (
              <option key={t.code} value={t.code}>
                {t.label}
              </option>
            ))}
          </SelectField>
        ))}

      <Field
        label="City"
        maxLength={60}
        autoComplete="address-level2"
        value={address.city}
        onChange={(e) => update("city", e.target.value)}
        error={errors.city}
        required
      />

      <div style={pair}>
        <Field
          label="State"
          autoComplete="address-level1"
          value={address.state}
          onChange={(e) => update("state", e.target.value)}
          required
          maxLength={2}
          pattern={STATE_PATTERN}
          error={errors.state}
          help="Two letters, such as CO."
        />
        <Field
          label="ZIP"
          mono
          inputMode="numeric"
          autoComplete="postal-code"
          maxLength={10}
          pattern={ZIP_PATTERN}
          value={address.zip_code}
          onChange={(e) => update("zip_code", e.target.value)}
          error={errors.zip_code}
          required
        />
      </div>

      {error}

      <Button
        type="submit"
        variant="primary"
        block
        disabled={busy || (hasUnit && loadingTypes)}
      >
        {busy ? "Saving…" : submitLabel}
      </Button>
      {onCancel && (
        <Button
          variant="quiet"
          style={{ alignSelf: "center" }}
          onClick={onCancel}
          disabled={busy}
        >
          Cancel
        </Button>
      )}
    </form>
  );
}
