import { useState } from "react";
import {
  E911AddressForm,
  type E911AddressInput,
} from "../../components/E911AddressForm";
import { Button, Notice } from "../../components/ui";
import { useWizardE911 } from "../../hooks/useWizardE911";

export function E911Step() {
  const {
    addressTypes,
    isLoadingAddressTypes,
    addressTypesFailed,
    retryAddressTypes,
    configureE911,
    isConfiguring,
    configResult,
    configError,
    configErrorMessage,
    resetConfig,
    skipE911,
    isSkipping,
  } = useWizardE911();

  const [showSkipWarning, setShowSkipWarning] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);

  async function handleConfigure(address: E911AddressInput) {
    resetConfig();
    try {
      await configureE911(address);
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

      <E911AddressForm
        addressTypes={addressTypes}
        loadingTypes={isLoadingAddressTypes}
        typesFailed={addressTypesFailed}
        onRetryTypes={retryAddressTypes}
        busy={isConfiguring}
        onSubmit={(address) => void handleConfigure(address)}
        error={
          configError && (
            <Notice tone="danger" title="We couldn't save this address">
              {configErrorMessage}
            </Notice>
          )
        }
      />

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
