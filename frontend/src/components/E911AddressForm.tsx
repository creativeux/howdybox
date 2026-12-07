import { useState, type FormEvent, type ReactNode } from "react";
import type { E911AddressType } from "../api/generated/models";
import { SelectField } from "../pages/wizard/parts";
import { Button, Field } from "./ui";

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
  defaults = {},
  busy = false,
  submitLabel = "Save address",
  error,
  onSubmit,
  onCancel,
}: E911AddressFormProps) {
  const [firstName, setFirstName] = useState(defaults.firstName ?? "");
  const [lastName, setLastName] = useState(defaults.lastName ?? "");
  const [addressType, setAddressType] = useState("");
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
  const selectedType = addressType || typeOnFile || addressTypes[0]?.code || "";

  function update(field: keyof typeof address, value: string) {
    setAddress((prev) => ({ ...prev, [field]: value }));
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const { address_number, ...rest } = address;
    const unit = address_number.trim();
    onSubmit({
      full_name: `${firstName} ${lastName}`,
      ...rest,
      // The carrier's types are kinds of unit, so a house has neither.
      ...(unit ? { address_number: unit, address_type: selectedType } : {}),
      country: "US",
    });
  }

  const pair = { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 };

  return (
    <form onSubmit={handleSubmit} className="fa-stack">
      <div style={pair}>
        <Field
          label="First name"
          maxLength={49}
          autoComplete="given-name"
          value={firstName}
          onChange={(e) => setFirstName(e.target.value)}
          required
        />
        <Field
          label="Last name"
          maxLength={49}
          autoComplete="family-name"
          value={lastName}
          onChange={(e) => setLastName(e.target.value)}
          required
        />
      </div>

      <Field
        label="Email"
        maxLength={254}
        type="email"
        autoComplete="email"
        value={address.email}
        onChange={(e) => update("email", e.target.value)}
        required
      />

      <div style={{ ...pair, gridTemplateColumns: "1fr 2fr" }}>
        <Field
          label="Street number"
          maxLength={20}
          value={address.street_number}
          onChange={(e) => update("street_number", e.target.value)}
          required
        />
        <Field
          label="Street name"
          maxLength={100}
          value={address.street_name}
          onChange={(e) => update("street_name", e.target.value)}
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

      {address.address_number.trim() && (
        <SelectField
          label="Kind of unit"
          value={selectedType}
          onChange={(e) => setAddressType(e.target.value)}
          disabled={loadingTypes}
          required
        >
          {addressTypes.map((t) => (
            <option key={t.code} value={t.code}>
              {t.label}
            </option>
          ))}
        </SelectField>
      )}

      <Field
        label="City"
        maxLength={60}
        autoComplete="address-level2"
        value={address.city}
        onChange={(e) => update("city", e.target.value)}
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
          help="Two letters, such as CO."
        />
        <Field
          label="ZIP"
          mono
          inputMode="numeric"
          autoComplete="postal-code"
          maxLength={10}
          value={address.zip_code}
          onChange={(e) => update("zip_code", e.target.value)}
          required
        />
      </div>

      {error}

      <Button type="submit" variant="primary" block disabled={busy}>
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
