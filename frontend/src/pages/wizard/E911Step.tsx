import { useState } from "react";
import { useWizardE911 } from "../../hooks/useWizardE911";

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

  async function handleConfigure(e: React.FormEvent) {
    e.preventDefault();
    resetConfig();
    await configureE911({
      full_name: `${firstName} ${lastName}`,
      address_type: addressType || addressTypes[0]?.code || "1",
      ...address,
    });
  }

  async function handleSkip() {
    await skipE911();
  }

  if (configResult?.configured) {
    return (
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
        <div className="h-1 bg-[#2d7a4f]" />
        <div className="p-6">
          <div className="mb-2 flex items-center gap-2">
            <svg
              className="h-5 w-5 text-[#2d7a4f]"
              viewBox="0 0 20 20"
              fill="currentColor"
            >
              <path
                fillRule="evenodd"
                d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                clipRule="evenodd"
              />
            </svg>
            <h3 className="text-sm font-bold text-[#2d7a4f]">
              E911 Configured
            </h3>
          </div>
          <p className="text-sm text-[#2c2316]">
            {configResult.address_summary}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-2 text-sm font-bold text-[#2c2316]">
            Emergency Services (E911)
          </h3>
          <p className="mb-1 text-sm text-[#8c7e6e]">
            Let&apos;s make sure 911 works from your kid&apos;s phone.
          </p>
          <p className="mb-4 text-xs text-[#b0a494]">
            Cost: $1.50 setup + $1.50/month
          </p>

          <div className="mb-4 rounded-lg bg-[#faf6eb] px-3 py-2">
            <p className="text-xs font-medium text-[#8c6d1f]">
              This must be the physical location where the phone is installed.
              No P.O. boxes.
            </p>
          </div>

          <form onSubmit={handleConfigure} className="space-y-3">
            <div>
              <label
                htmlFor="address-type"
                className="mb-1 block text-xs font-medium text-[#2c2316]"
              >
                Address Type
              </label>
              <select
                id="address-type"
                value={addressType || addressTypes[0]?.code || ""}
                onChange={(e) => setAddressType(e.target.value)}
                disabled={isLoadingAddressTypes}
                required
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] outline-none focus:border-[#c27d0e]"
              >
                {addressTypes.map((t) => (
                  <option key={t.code} value={t.code}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="first-name"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  First Name
                </label>
                <input
                  id="first-name"
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  required
                  placeholder="John"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
              <div>
                <label
                  htmlFor="last-name"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  Last Name
                </label>
                <input
                  id="last-name"
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  required
                  placeholder="Doe"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="email"
                className="mb-1 block text-xs font-medium text-[#2c2316]"
              >
                Email
              </label>
              <input
                id="email"
                type="email"
                value={address.email}
                onChange={(e) => updateField("email", e.target.value)}
                required
                placeholder="you@example.com"
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
              />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label
                  htmlFor="street-number"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  Street #
                </label>
                <input
                  id="street-number"
                  value={address.street_number}
                  onChange={(e) => updateField("street_number", e.target.value)}
                  required
                  placeholder="123"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
              <div className="col-span-2">
                <label
                  htmlFor="street-name"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  Street Name
                </label>
                <input
                  id="street-name"
                  value={address.street_name}
                  onChange={(e) => updateField("street_name", e.target.value)}
                  required
                  placeholder="Main St"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label
                  htmlFor="city"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  City
                </label>
                <input
                  id="city"
                  value={address.city}
                  onChange={(e) => updateField("city", e.target.value)}
                  required
                  placeholder="Anytown"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
              <div>
                <label
                  htmlFor="state"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  State
                </label>
                <input
                  id="state"
                  value={address.state}
                  onChange={(e) => updateField("state", e.target.value)}
                  required
                  maxLength={2}
                  placeholder="CO"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
              <div>
                <label
                  htmlFor="zip"
                  className="mb-1 block text-xs font-medium text-[#2c2316]"
                >
                  ZIP
                </label>
                <input
                  id="zip"
                  value={address.zip_code}
                  onChange={(e) => updateField("zip_code", e.target.value)}
                  required
                  placeholder="12345"
                  className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
                />
              </div>
            </div>

            {configError && (
              <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2">
                <p className="text-sm text-[#b83d2e]">{configError.message}</p>
              </div>
            )}

            <button
              type="submit"
              disabled={isConfiguring}
              className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
            >
              {isConfiguring ? "Configuring..." : "Set Up E911"}
            </button>
          </form>
        </div>
      </div>

      {/* Skip E911 */}
      {!showSkipWarning ? (
        <button
          type="button"
          onClick={() => setShowSkipWarning(true)}
          className="w-full text-center text-xs text-[#b0a494] hover:text-[#8c7e6e]"
        >
          Skip E911 setup
        </button>
      ) : (
        <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] p-5">
          <h4 className="mb-2 text-sm font-bold text-[#b83d2e]">
            Warning: No Emergency Services
          </h4>
          <p className="mb-3 text-sm text-[#8c7e6e]">
            Without E911, dialing 911 from this phone will not connect to
            emergency services. This phone will not be usable for emergencies.
          </p>
          <label className="mb-3 flex items-center gap-2 text-sm text-[#2c2316]">
            <input
              type="checkbox"
              checked={acknowledged}
              onChange={(e) => setAcknowledged(e.target.checked)}
              className="rounded border-[#e0d8ca]"
            />
            I understand and accept the risk
          </label>
          <div className="flex gap-3">
            <button
              type="button"
              onClick={() => {
                setShowSkipWarning(false);
                setAcknowledged(false);
              }}
              className="flex-1 rounded-lg border-[1.5px] border-[#e0d8ca] px-4 py-2 text-sm font-medium text-[#8c7e6e] hover:bg-[#f0ece4]"
            >
              Go Back
            </button>
            <button
              type="button"
              onClick={handleSkip}
              disabled={!acknowledged || isSkipping}
              className="flex-1 rounded-lg bg-[#b83d2e] px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              {isSkipping ? "Skipping..." : "Skip E911"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
