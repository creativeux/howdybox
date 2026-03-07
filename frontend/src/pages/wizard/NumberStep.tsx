import { useState } from "react";
import { useWizardNumbers } from "../../hooks/useWizardNumbers";
import type { AvailableNumber, BillingType } from "../../types/wizard";

function NumberCard({
  number,
  isSelected,
  onClick,
}: {
  number: AvailableNumber;
  isSelected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-xl border-[1.5px] p-4 text-left transition-all ${
        isSelected
          ? "border-[#c27d0e] bg-[#faf6eb] shadow-sm"
          : "border-[#e0d8ca] bg-[#fdfcf9] hover:border-[#c9bfaf]"
      }`}
    >
      <p className="font-mono text-base font-bold text-[#2c2316]">
        {number.display_number}
      </p>
      <p className="mt-1 text-xs text-[#8c7e6e]">{number.rate_center}</p>
      <div className="mt-2 flex items-center gap-3">
        <span className="text-xs text-[#8c7e6e]">
          ${number.per_minute_monthly}/mo
        </span>
        {number.sms_capable && (
          <span className="rounded bg-[#e8f0ea] px-1.5 py-0.5 text-[10px] font-semibold text-[#2d7a4f]">
            SMS
          </span>
        )}
      </div>
    </button>
  );
}

export function NumberStep() {
  const {
    country,
    setCountry,
    locations,
    isLoadingLocations,
    location,
    setLocation,
    rateCenters,
    isLoadingRateCenters,
    rateCenter,
    setRateCenter,
    numbers,
    isLoadingNumbers,
    purchaseNumber,
    isPurchasing,
    purchaseError,
    resetPurchase,
  } = useWizardNumbers();

  const [selectedDid, setSelectedDid] = useState("");
  const [billingType, setBillingType] = useState<BillingType>("per_minute");
  const [friendlyName, setFriendlyName] = useState("");

  const selectedNumber = numbers.find((n) => n.did === selectedDid);

  async function handlePurchase() {
    if (!selectedDid) return;
    resetPurchase();
    await purchaseNumber({
      did: selectedDid,
      billingType,
      friendlyName: friendlyName || undefined,
    });
  }

  return (
    <div className="space-y-6">
      {/* Country toggle */}
      <div className="flex gap-2">
        {(["US", "CA"] as const).map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => setCountry(c)}
            className={`rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
              country === c
                ? "bg-[#2c2316] text-[#f0ece4] shadow-sm"
                : "border-[1.5px] border-[#e0d8ca] text-[#8c7e6e] hover:bg-[#f0ece4]"
            }`}
          >
            {c === "US" ? "United States" : "Canada"}
          </button>
        ))}
      </div>

      {/* Location selector */}
      <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="space-y-4 p-6">
          <div>
            <label
              htmlFor="location"
              className="mb-1 block text-sm font-medium text-[#2c2316]"
            >
              {country === "US" ? "State" : "Province"}
            </label>
            <select
              id="location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              disabled={isLoadingLocations}
              className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] outline-none focus:border-[#c27d0e]"
            >
              <option value="">
                {isLoadingLocations ? "Loading..." : "Select..."}
              </option>
              {locations.map((loc) => (
                <option key={loc.value} value={loc.value}>
                  {loc.label}
                </option>
              ))}
            </select>
          </div>

          {location && (
            <div>
              <label
                htmlFor="rate-center"
                className="mb-1 block text-sm font-medium text-[#2c2316]"
              >
                City / Rate Center
              </label>
              <select
                id="rate-center"
                value={rateCenter}
                onChange={(e) => setRateCenter(e.target.value)}
                disabled={isLoadingRateCenters}
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] outline-none focus:border-[#c27d0e]"
              >
                <option value="">
                  {isLoadingRateCenters ? "Loading..." : "Select..."}
                </option>
                {rateCenters.map((rc) => (
                  <option key={rc.value} value={rc.value}>
                    {rc.label}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {/* Numbers grid */}
      {rateCenter && (
        <div>
          {isLoadingNumbers ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }).map((_, i) => (
                <div
                  key={i}
                  className="h-24 animate-pulse rounded-xl bg-[#ece6da]/60"
                />
              ))}
            </div>
          ) : numbers.length === 0 ? (
            <div className="rounded-2xl border-[1.5px] border-dashed border-[#e0d8ca] bg-[#fdfcf9] py-8 text-center">
              <p className="text-sm text-[#b0a494]">
                No numbers available in this area. Try a different rate center.
              </p>
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {numbers.map((num) => (
                <NumberCard
                  key={num.did}
                  number={num}
                  isSelected={selectedDid === num.did}
                  onClick={() => setSelectedDid(num.did)}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {/* Purchase panel */}
      {selectedNumber && (
        <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
          <div className="h-1 bg-[#c27d0e]" />
          <div className="space-y-4 p-6">
            <p className="font-mono text-lg font-bold text-[#2c2316]">
              {selectedNumber.display_number}
            </p>

            <div>
              <label
                htmlFor="friendly-name"
                className="mb-1 block text-sm font-medium text-[#2c2316]"
              >
                Phone Name (optional)
              </label>
              <input
                id="friendly-name"
                type="text"
                value={friendlyName}
                onChange={(e) => setFriendlyName(e.target.value)}
                placeholder="e.g., Kitchen Rotary"
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
              />
            </div>

            <div>
              <p className="mb-2 text-sm font-medium text-[#2c2316]">Billing</p>
              <div className="flex gap-3">
                {(
                  [
                    [
                      "per_minute",
                      "Per Minute",
                      `$${selectedNumber.per_minute_monthly}/mo + $${selectedNumber.per_minute_rate}/min`,
                    ],
                    ["flat", "Flat Rate", `$${selectedNumber.flat_monthly}/mo`],
                  ] as const
                ).map(([type, label, desc]) => (
                  <button
                    key={type}
                    type="button"
                    onClick={() => setBillingType(type)}
                    className={`flex-1 rounded-lg border-[1.5px] p-3 text-left transition-all ${
                      billingType === type
                        ? "border-[#c27d0e] bg-[#faf6eb]"
                        : "border-[#e0d8ca] hover:border-[#c9bfaf]"
                    }`}
                  >
                    <p className="text-sm font-semibold text-[#2c2316]">
                      {label}
                    </p>
                    <p className="text-xs text-[#8c7e6e]">{desc}</p>
                  </button>
                ))}
              </div>
            </div>

            {purchaseError && (
              <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2">
                <p className="text-sm text-[#b83d2e]">
                  {purchaseError.message}
                </p>
              </div>
            )}

            <button
              type="button"
              onClick={handlePurchase}
              disabled={isPurchasing}
              className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
            >
              {isPurchasing ? "Purchasing..." : "Get This Number"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
