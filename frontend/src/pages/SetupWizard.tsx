import { useCallback, useState, type ComponentType } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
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
import { WelcomeStep } from "./wizard/WelcomeStep";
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
  const [completionResult, setCompletionResult] =
    useState<WizardCompleteResponse | null>(null);
  const [selectedPath, setSelectedPath] = useState<WizardPath>("full");

  const handleComplete = useCallback((result: WizardCompleteResponse) => {
    setCompletionResult(result);
  }, []);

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
      <div className="relative min-h-screen bg-[#f5f2ec] p-8">
        <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />
        <div className="relative mx-auto max-w-3xl">
          <div className="space-y-4">
            {Array.from({ length: 3 }).map((_, i) => (
              <div
                key={i}
                className="h-24 animate-pulse rounded-2xl bg-[#ece6da]/60"
              />
            ))}
          </div>
        </div>
      </div>
    );
  }

  // No active session — show path selection to start
  if (hasNoSession) {
    return (
      <div className="relative min-h-screen bg-[#f5f2ec] p-8">
        <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />
        <div className="relative mx-auto max-w-3xl">
          <div className="mb-6">
            <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
              Setup Wizard
            </h1>
            <p className="mt-1 text-sm text-[#8c7e6e]">
              Let&apos;s get your phone up and running
            </p>
            <div className="mt-3 flex items-center gap-2">
              <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
              <div className="h-px flex-1 bg-[#e0d8ca]" />
            </div>
          </div>

          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2">
              <button
                type="button"
                onClick={() => setSelectedPath("full")}
                className={`legacy-card rounded-2xl border-[1.5px] p-6 text-left transition-all ${
                  selectedPath === "full"
                    ? "border-[#c27d0e] bg-[#fdfcf9] shadow-md"
                    : "border-[#e0d8ca] bg-[#fdfcf9] hover:border-[#c9bfaf]"
                }`}
              >
                <div className="mb-2 text-2xl">📦</div>
                <h3 className="text-sm font-bold text-[#2c2316]">
                  Starting from scratch
                </h3>
                <p className="mt-1 text-xs text-[#8c7e6e]">
                  I need help setting up the hardware and everything else
                </p>
              </button>

              <button
                type="button"
                onClick={() => setSelectedPath("has_hardware")}
                className={`legacy-card rounded-2xl border-[1.5px] p-6 text-left transition-all ${
                  selectedPath === "has_hardware"
                    ? "border-[#c27d0e] bg-[#fdfcf9] shadow-md"
                    : "border-[#e0d8ca] bg-[#fdfcf9] hover:border-[#c9bfaf]"
                }`}
              >
                <div className="mb-2 text-2xl">🔌</div>
                <h3 className="text-sm font-bold text-[#2c2316]">
                  I already have the hardware
                </h3>
                <p className="mt-1 text-xs text-[#8c7e6e]">
                  My ATA is connected — I just need the phone service
                </p>
              </button>
            </div>

            <button
              type="button"
              onClick={() => startWizard(selectedPath)}
              disabled={isStarting}
              className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
            >
              {isStarting ? "Starting..." : "Begin Setup"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Non-404 error
  if (error && !is404) {
    return (
      <div className="relative min-h-screen bg-[#f5f2ec] p-8">
        <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />
        <div className="relative mx-auto max-w-3xl">
          <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-5 py-4">
            <p className="text-sm font-medium text-[#b83d2e]">
              Something went wrong loading the wizard. Please try again.
            </p>
            <button
              type="button"
              onClick={() => navigate(0)}
              className="mt-2 text-sm text-[#c27d0e] hover:underline"
            >
              Reload
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!status) return null;

  // Completion screen
  if (completionResult) {
    return (
      <WizardLayout currentStep="complete" path={status.path}>
        <CompletionStep result={completionResult} />
      </WizardLayout>
    );
  }

  // Active wizard — render current step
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
      {status.current_step === "did_purchase" && <NumberStep />}
      {status.current_step === "sub_account" && <SubAccountStep />}
      {status.current_step === "ata_config" && <ATAConfigStep />}
      {status.current_step === "e911_setup" && <E911Step />}
      {status.current_step === "test_call" && (
        <TestCallStep status={status} onComplete={handleComplete} />
      )}
    </WizardLayout>
  );
}
