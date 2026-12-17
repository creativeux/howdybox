import { useState } from "react";
import {
  Button,
  Card,
  ChoiceGroup,
  Field,
  Icon,
  Notice,
  SegmentedControl,
} from "../../components/ui";
import {
  useWizardNumbers,
  type NumberArea,
} from "../../hooks/useWizardNumbers";
import type { AvailableNumber, BillingType } from "../../types/wizard";
import { BackButton, SelectField, StepSkeleton } from "./parts";

const COUNTRIES = [
  { value: "US", label: "United States" },
  { value: "CA", label: "Canada" },
] as const;

function NumberRow({
  number,
  showPrice,
  onClick,
}: {
  number: AvailableNumber;
  showPrice: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="hb-row fa-rowlink"
      style={{
        width: "100%",
        borderLeft: 0,
        borderRight: 0,
        borderBottom: 0,
        background: "transparent",
        font: "inherit",
        textAlign: "left",
      }}
      onClick={onClick}
    >
      <span className="hb-grow">
        <span className="hb-name hb-mono">{number.display_number}</span>
        <span className="hb-sub">
          {number.rate_center}
          {showPrice && ` · $${number.per_minute_monthly} a month`}
          {number.sms_capable && " · SMS"}
        </span>
      </span>
      <Icon name="chevron-right" />
    </button>
  );
}

interface NumberStepProps {
  /**
   * Ask for the phone's name here. Only for a setup whose line step did not
   * ask for it (started before it did); otherwise the phone was named there.
   */
  askForName?: boolean;
  /** Where to start looking, with what to call it ("Area" otherwise). */
  initialArea?: NumberArea;
  areaLabel?: string;
  /**
   * The billing type every number is bought with, where the household does
   * not choose or pay for it number by number. Hides the choice and the
   * carrier's prices.
   */
  fixedBillingType?: BillingType;
}

export function NumberStep({
  askForName = false,
  initialArea,
  areaLabel = "Area",
  fixedBillingType,
}: NumberStepProps = {}) {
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
    isFindingArea,
    numbers,
    isLoadingNumbers,
    purchaseNumber,
    isPurchasing,
    purchaseError,
    resetPurchase,
  } = useWizardNumbers(initialArea);

  const [selectedDid, setSelectedDid] = useState("");
  const [billingType, setBillingType] = useState<BillingType>(
    fixedBillingType ?? "per_minute",
  );
  const [friendlyName, setFriendlyName] = useState("");
  const [locationLocked, setLocationLocked] = useState(
    initialArea !== undefined,
  );
  const [numberFilter, setNumberFilter] = useState("");

  const allSelected = !!location && !!rateCenter;
  const isCollapsed = allSelected && locationLocked;

  const countryLabel = country === "US" ? "United States" : "Canada";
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
        friendlyName: (askForName && friendlyName.trim()) || undefined,
      });
    } catch {
      // The hook reports the failure as purchaseError.
    }
  }

  return (
    <>
      <h1 className="fa-h1-lg">Choose a phone number</h1>
      <p className="fa-lead">
        This is the number family and friends will call.{" "}
        {isCollapsed || isFindingArea
          ? "Pick one you like."
          : "Pick the area it should be from, then a number you like."}
      </p>

      {isFindingArea ? (
        <StepSkeleton label="Loading numbers" height={220} />
      ) : isCollapsed ? (
        <Card
          className="fa-line"
          style={{ justifyContent: "space-between", padding: "8px 16px" }}
        >
          <span>
            <span className="fa-small" style={{ display: "block" }}>
              {areaLabel}
            </span>
            <b>
              {countryLabel} / {locationLabel} / {rateCenterLabel}
            </b>
          </span>
          <Button variant="quiet" onClick={() => setLocationLocked(false)}>
            Change
          </Button>
        </Card>
      ) : (
        <>
          <SegmentedControl
            label="Country"
            segments={COUNTRIES}
            value={country}
            onChange={setCountry}
          />

          <SelectField
            label={country === "US" ? "State" : "Province"}
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            disabled={isLoadingLocations}
          >
            <option value="">
              {isLoadingLocations ? "Loading…" : "Select…"}
            </option>
            {locations.map((loc) => (
              <option key={loc.value} value={loc.value}>
                {loc.label}
              </option>
            ))}
          </SelectField>

          {location && (
            <SelectField
              label="City or area"
              value={rateCenter}
              onChange={(e) => {
                setRateCenter(e.target.value);
                if (e.target.value) setLocationLocked(true);
              }}
              disabled={isLoadingRateCenters}
            >
              <option value="">
                {isLoadingRateCenters ? "Loading…" : "Select…"}
              </option>
              {rateCenters.map((rc) => (
                <option key={rc.value} value={rc.value}>
                  {rc.label}
                </option>
              ))}
            </SelectField>
          )}
        </>
      )}

      {rateCenter &&
        (isLoadingNumbers ? (
          <StepSkeleton label="Loading numbers" height={220} />
        ) : numbers.length === 0 ? (
          <Notice title="No numbers are available in this area">
            Try a different city or area.
          </Notice>
        ) : selectedNumber ? (
          <>
            <Card>
              <span className="hb-number-value" style={{ display: "block" }}>
                {selectedNumber.display_number}
              </span>
              <span className="fa-small">
                {selectedNumber.rate_center}
                {selectedNumber.sms_capable && " · SMS"}
              </span>
            </Card>

            {askForName && (
              <Field
                label="Phone name (optional)"
                value={friendlyName}
                maxLength={60}
                onChange={(e) => setFriendlyName(e.target.value)}
                help="What you'll call this phone in the app, for example Kitchen rotary."
              />
            )}

            {!fixedBillingType && (
              <ChoiceGroup<BillingType>
                label="Billing"
                choices={[
                  {
                    value: "per_minute",
                    title: "Per minute",
                    description: `$${selectedNumber.per_minute_monthly} a month plus $${selectedNumber.per_minute_rate} a minute`,
                  },
                  {
                    value: "flat",
                    title: "Flat rate",
                    description: `$${selectedNumber.flat_monthly} a month`,
                  },
                ]}
                value={billingType}
                onChange={setBillingType}
                disabled={isPurchasing}
              />
            )}

            {purchaseError && (
              <Notice tone="danger" title="We couldn't get this number">
                {purchaseError.message}
                <span style={{ display: "block" }}>
                  Try again, or choose a different number.
                </span>
              </Notice>
            )}

            <p className="fa-small">
              Once you get this number it is yours and can&apos;t be returned.
              You&apos;ll still need to finish the remaining setup steps.
            </p>

            <Button
              variant="primary"
              block
              onClick={handlePurchase}
              disabled={isPurchasing}
            >
              {isPurchasing ? "Getting your number…" : "Get this number"}
            </Button>
            <BackButton onClick={() => setSelectedDid("")}>
              Choose a different number
            </BackButton>
          </>
        ) : (
          <>
            <Field
              label="Filter by number"
              inputMode="numeric"
              mono
              value={numberFilter}
              onChange={(e) =>
                setNumberFilter(e.target.value.replace(/[^\d]/g, ""))
              }
              help="Type digits you'd like the number to contain."
            />
            {filteredNumbers.length === 0 ? (
              <p className="hb-muted" style={{ textAlign: "center" }}>
                No numbers contain &ldquo;{numberFilter}&rdquo;.
              </p>
            ) : (
              <div className="hb-card hb-list">
                {filteredNumbers.map((num) => (
                  <NumberRow
                    key={num.did}
                    number={num}
                    showPrice={!fixedBillingType}
                    onClick={() => setSelectedDid(num.did)}
                  />
                ))}
              </div>
            )}
          </>
        ))}
    </>
  );
}
