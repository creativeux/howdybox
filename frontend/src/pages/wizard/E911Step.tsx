import { useState, type FormEvent } from "react";
import { Button, Field, Notice } from "../../components/ui";
import { useWizardE911 } from "../../hooks/useWizardE911";
import { SelectField } from "./parts";

export function E911Step() {
  const {
    addressTypes,
    isLoadingAddressTypes,
    configureE911,
    isConfiguring,
    configResult,
    configError,
    resetConfig,
    skipE911,
    isSkipping,
  } = useWizardE911();

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [addressType, setAddressType] = useState("");
  const [address, setAddress] = useState({
    street_number: "",
    street_name: "",
    city: "",
    state: "",
    zip_code: "",
    email: "",
    country: "US",
  });
  const [showSkipWarning, setShowSkipWarning] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);

  function updateField(field: keyof typeof address, value: string) {
    setAddress((prev) => ({ ...prev, [field]: value }));
  }

  async function handleConfigure(e: FormEvent) {
    e.preventDefault();
    resetConfig();
    try {
      await configureE911({
        full_name: `${firstName} ${lastName}`,
        address_type: addressType || addressTypes[0]?.code || "1",
        ...address,
      });
    } catch {
      // The hook reports the failure as configError.
    }
  }

  async function handleSkip() {
    await skipE911();
  }

  if (configResult?.configured) {
    return (
      <>
        <h1 className="fa-h1-lg">Your 911 address is saved</h1>
        <Notice tone="success" title="911 calls from this phone go to">
          {configResult.address_summary}
        </Notice>
      </>
    );
  }

  return (
    <>
      <h1 className="fa-h1-lg">Where does this phone live?</h1>
      <p className="fa-lead">
        If someone calls 911 from this phone, responders are sent to this
        address. Use the home where the phone is plugged in. A P.O. box
        won&apos;t work.
      </p>
      <p className="fa-small">Cost: $1.50 to set up, then $1.50 a month.</p>

      <form onSubmit={handleConfigure} className="fa-stack">
        <SelectField
          label="Address type"
          value={addressType || addressTypes[0]?.code || ""}
          onChange={(e) => setAddressType(e.target.value)}
          disabled={isLoadingAddressTypes}
          required
        >
          {addressTypes.map((t) => (
            <option key={t.code} value={t.code}>
              {t.label}
            </option>
          ))}
        </SelectField>

        <div
          style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}
        >
          <Field
            label="First name"
            autoComplete="given-name"
            value={firstName}
            onChange={(e) => setFirstName(e.target.value)}
            required
          />
          <Field
            label="Last name"
            autoComplete="family-name"
            value={lastName}
            onChange={(e) => setLastName(e.target.value)}
            required
          />
        </div>

        <Field
          label="Email"
          type="email"
          autoComplete="email"
          value={address.email}
          onChange={(e) => updateField("email", e.target.value)}
          required
        />

        <div
          style={{ display: "grid", gridTemplateColumns: "1fr 2fr", gap: 12 }}
        >
          <Field
            label="Street number"
            value={address.street_number}
            onChange={(e) => updateField("street_number", e.target.value)}
            required
          />
          <Field
            label="Street name"
            value={address.street_name}
            onChange={(e) => updateField("street_name", e.target.value)}
            required
          />
        </div>

        <Field
          label="City"
          autoComplete="address-level2"
          value={address.city}
          onChange={(e) => updateField("city", e.target.value)}
          required
        />

        <div
          style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}
        >
          <Field
            label="State"
            autoComplete="address-level1"
            value={address.state}
            onChange={(e) => updateField("state", e.target.value)}
            required
            maxLength={2}
            help="Two letters, such as CO."
          />
          <Field
            label="ZIP"
            mono
            inputMode="numeric"
            autoComplete="postal-code"
            value={address.zip_code}
            onChange={(e) => updateField("zip_code", e.target.value)}
            required
          />
        </div>

        {configError && (
          <Notice tone="danger" title="We couldn't save this address">
            {configError.message}
            <span style={{ display: "block" }}>
              Check the address and try again.
            </span>
          </Notice>
        )}

        <Button type="submit" variant="primary" block disabled={isConfiguring}>
          {isConfiguring ? "Saving…" : "Save address"}
        </Button>
      </form>

      {!showSkipWarning ? (
        <Button
          variant="quiet"
          style={{ alignSelf: "center" }}
          onClick={() => setShowSkipWarning(true)}
        >
          Skip 911 address
        </Button>
      ) : (
        <>
          <Notice
            tone="danger"
            title="Without a 911 address, 911 will not work from this phone"
          >
            Dialing 911 will not reach emergency services, so this phone
            can&apos;t be used in an emergency.
          </Notice>
          <label className="fa-line" style={{ minHeight: 44 }}>
            <input
              type="checkbox"
              checked={acknowledged}
              onChange={(e) => setAcknowledged(e.target.checked)}
              style={{ width: 20, height: 20, flex: "none" }}
            />
            I understand and accept the risk
          </label>
          <div className="fa-line">
            <Button
              block
              onClick={() => {
                setShowSkipWarning(false);
                setAcknowledged(false);
              }}
            >
              Go back
            </Button>
            <Button
              variant="danger"
              block
              onClick={handleSkip}
              disabled={!acknowledged || isSkipping}
            >
              {isSkipping ? "Skipping…" : "Skip without 911"}
            </Button>
          </div>
        </>
      )}
    </>
  );
}
