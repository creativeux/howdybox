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
  const [locationLocked, setLocationLocked] = useState(false);
  const [numberFilter, setNumberFilter] = useState("");

  const allSelected = !!location && !!rateCenter;
  const isCollapsed = allSelected && locationLocked;

  const locationLabel = locations.find((l) => l.value === location)?.label;
  const rateCenterLabel = rateCenters.find(
    (rc) => rc.value === rateCenter,
  )?.label;

  const digits = numberFilter.replace(/\D/g, "");
  const filteredNumbers = digits
    ? numbers.filter((n) => n.did.includes(digits))
    : numbers;

  const selectedNumber = numbers.find((n) => n.did === selectedDid);

  async function handlePurchase() {
    if (!selectedDid) return;
    resetPurchase();
    try {
      await purchaseNumber({
        did: selectedDid,
        billingType,
        friendlyName: friendlyName || undefined,
      });
    } catch {
      // Error state is tracked by TanStack Query via purchaseError
    }
  }

  return (
    <div className="space-y-6">
      {/* Location selector */}
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        {isCollapsed ? (
          <div className="flex items-center justify-between px-6 py-4">
            <p className="text-sm text-[#2c2316]">
              <span className="font-medium">
                {country === "US" ? "United States" : "Canada"}
              </span>
              <span className="mx-1.5 text-[#c9bfaf]">/</span>
              <span className="font-medium">{locationLabel}</span>
              <span className="mx-1.5 text-[#c9bfaf]">/</span>
              <span className="font-medium">{rateCenterLabel}</span>
            </p>
            <button
              type="button"
              onClick={() => setLocationLocked(false)}
              className="text-sm font-medium text-[#c27d0e] hover:text-[#a96b0c]"
            >
              Change
            </button>
          </div>
        ) : (
          <div className="space-y-4 p-6">
            {/* Country */}
            <div>
              <p className="mb-1.5 text-sm font-medium text-[#2c2316]">
                Country
              </p>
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
            </div>

            {/* State / Province */}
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

            {/* City / Rate Center */}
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
                  onChange={(e) => {
                    setRateCenter(e.target.value);
                    if (e.target.value) setLocationLocked(true);
                  }}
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
        )}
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
          ) : selectedNumber ? (
            <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#c27d0e] bg-[#fdfcf9] shadow-md">
              <div className="h-1 bg-[#c27d0e]" />
              <div className="space-y-5 p-6">
                {/* Selected number header */}
                <div className="flex items-start justify-between">
                  <div>
                    <p className="font-mono text-xl font-bold text-[#2c2316]">
                      {selectedNumber.display_number}
                    </p>
                    <p className="mt-0.5 text-xs text-[#8c7e6e]">
                      {selectedNumber.rate_center}
                      {selectedNumber.sms_capable && (
                        <span className="ml-2 inline-block rounded bg-[#e8f0ea] px-1.5 py-0.5 text-[10px] font-semibold text-[#2d7a4f]">
                          SMS
                        </span>
                      )}
                    </p>
                  </div>
                </div>

                {/* Phone name */}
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

                {/* Billing type */}
                <div>
                  <p className="mb-2 text-sm font-medium text-[#2c2316]">
                    Billing
                  </p>
                  <div className="flex gap-3">
                    {(
                      [
                        [
                          "per_minute",
                          "Per Minute",
                          `$${selectedNumber.per_minute_monthly}/mo + $${selectedNumber.per_minute_rate}/min`,
                        ],
                        [
                          "flat",
                          "Flat Rate",
                          `$${selectedNumber.flat_monthly}/mo`,
                        ],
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

                <p className="text-xs text-[#8c7e6e]">
                  Once purchased, this number is yours and cannot be returned.
                  You&apos;ll need to complete the remaining setup steps.
                </p>

                {/* Action buttons */}
                <div className="flex gap-3">
                  <button
                    type="button"
                    onClick={() => setSelectedDid("")}
                    className="flex-1 rounded-lg border-[1.5px] border-[#e0d8ca] px-5 py-3 text-sm font-semibold text-[#8c7e6e] transition-all hover:border-[#c9bfaf] hover:text-[#2c2316] active:scale-[0.97]"
                  >
                    Choose a different number
                  </button>
                  <button
                    type="button"
                    onClick={handlePurchase}
                    disabled={isPurchasing}
                    className="flex-1 rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
                  >
                    {isPurchasing ? "Purchasing..." : "Get This Number"}
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <input
                type="text"
                inputMode="numeric"
                value={numberFilter}
                onChange={(e) =>
                  setNumberFilter(e.target.value.replace(/[^\d]/g, ""))
                }
                placeholder="Filter by number..."
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
              />
              {filteredNumbers.length === 0 ? (
                <p className="py-4 text-center text-sm text-[#b0a494]">
                  No numbers match "{numberFilter}"
                </p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {filteredNumbers.map((num) => (
                    <NumberCard
                      key={num.did}
                      number={num}
                      isSelected={false}
                      onClick={() => setSelectedDid(num.did)}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
