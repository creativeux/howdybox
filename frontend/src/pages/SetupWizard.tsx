import { useCallback, useState, type ComponentType } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { Button, Notice } from "../components/ui";
import { useWizard } from "../hooks/useWizard";
import type {
  WizardCompleteResponse,
  WizardPath,
  WizardStep,
} from "../types/wizard";
import { AccountStep } from "./wizard/AccountStep";
import { ATAConfigStep } from "./wizard/ATAConfigStep";
import { CompletionStep } from "./wizard/CompletionStep";
import { E911Step } from "./wizard/E911Step";
import { HardwareStep } from "./wizard/HardwareStep";
import { NumberStep } from "./wizard/NumberStep";
import { SubAccountStep } from "./wizard/SubAccountStep";
import { TestCallStep } from "./wizard/TestCallStep";
import { StepSkeleton } from "./wizard/parts";
import { PathChoice, WelcomeStep } from "./wizard/WelcomeStep";
import { WizardLayout } from "./wizard/WizardLayout";

export interface SetupWizardProps {
  /** Passed through to AccountStep: rendered instead of
   *  ExternalProvisioningStep when the strategy is not byo_credentials. */
  externalProvisioningStep?: ComponentType;
}

export function SetupWizard({
  externalProvisioningStep,
}: SetupWizardProps = {}) {
  const navigate = useNavigate();
  const {
    status,
    isLoading,
    error,
    startWizard,
    isStarting,
    cancelWizard,
    isCancelling,
  } = useWizard();
  const [selectedPath, setSelectedPath] = useState<WizardPath>("full");

  // The done screen has its own address, so the frame around it can tell
  // that setup is finished (no "Save and exit" once there is nothing to save).
  const handleComplete = useCallback(
    (result: WizardCompleteResponse) => {
      navigate("/setup/done", { replace: true, state: { result } });
    },
    [navigate],
  );

  const CANCELLABLE_STEPS: Set<WizardStep> = new Set([
    "welcome",
    "account_connection",
    "hardware_guide",
    "sub_account",
    "did_purchase",
  ]);
  const canCancel = !!status && CANCELLABLE_STEPS.has(status.current_step);

  const is404 = error instanceof ApiError && error.status === 404;
  const hasNoSession = is404 || (!isLoading && !status && !error);

  if (isLoading) {
    return (
      <main className="fa-main fa-main-narrow">
        <StepSkeleton label="Loading setup" height={240} />
      </main>
    );
  }

  // No active session: choose a path to start one.
  if (hasNoSession) {
    return (
      <WizardLayout currentStep="welcome" path={selectedPath}>
        <PathChoice
          path={selectedPath}
          onPathChange={setSelectedPath}
          onBegin={() => startWizard(selectedPath)}
          isStarting={isStarting}
        />
      </WizardLayout>
    );
  }

  // Any other error.
  if (error && !is404) {
    return (
      <main className="fa-main fa-main-narrow">
        <h1 className="fa-h1">Set up your phone</h1>
        <Notice
          tone="danger"
          title="We couldn't load setup"
          action={<Button onClick={() => navigate(0)}>Reload</Button>}
        >
          Nothing was lost. Reload the page to try again.
        </Notice>
      </main>
    );
  }

  if (!status) return null;

  // Setup in progress: the current step.
  return (
    <WizardLayout
      currentStep={status.current_step}
      path={status.path}
      onCancel={() => cancelWizard()}
      isCancelling={isCancelling}
      canCancel={canCancel}
    >
      {status.current_step === "welcome" && <WelcomeStep status={status} />}
      {status.current_step === "account_connection" && (
        <AccountStep externalProvisioningStep={externalProvisioningStep} />
      )}
      {status.current_step === "hardware_guide" && <HardwareStep />}
      {status.current_step === "did_purchase" && (
        <NumberStep askForName={!lineWasNamed(status.step_data)} />
      )}
      {status.current_step === "sub_account" && <SubAccountStep />}
      {status.current_step === "ata_config" && <ATAConfigStep />}
      {status.current_step === "e911_setup" && <E911Step />}
      {status.current_step === "test_call" && (
        <TestCallStep status={status} onComplete={handleComplete} />
      )}
    </WizardLayout>
  );
}

/**
 * The screen after setup finishes. It is reached only from the last step,
 * which hands over the result; opened any other way (a reload, a bookmark)
 * there is nothing to show, so it goes Home.
 */
export function SetupDone() {
  const { state } = useLocation();
  const result = (state as { result?: WizardCompleteResponse } | null)?.result;
  if (!result) return <Navigate to="/" replace />;
  return (
    <WizardLayout currentStep="complete" path="full">
      <CompletionStep result={result} />
    </WizardLayout>
  );
}

/** Whether the line step asked for the phone's name (a setup started before
 * it did has no name recorded there, not even an empty one). */
function lineWasNamed(stepData: Record<string, unknown> | undefined): boolean {
  const line = stepData?.sub_account;
  return typeof line === "object" && line !== null && "friendly_name" in line;
}
