import type { WizardStep } from "../../types/wizard";
import { getStepsForPath } from "../../utils/wizard";

const STEP_LABELS: Record<string, string> = {
  welcome: "Welcome",
  account_connection: "Account",
  hardware_guide: "Hardware",
  did_purchase: "Number",
  sub_account: "Phone Account",
  ata_config: "ATA Config",
  e911_setup: "E911",
  test_call: "Test Call",
  complete: "Done",
};

function ProgressBar({
  steps,
  currentStep,
}: {
  steps: WizardStep[];
  currentStep: WizardStep;
}) {
  const currentIdx = steps.indexOf(currentStep);

  return (
    <div className="mb-8 flex items-center gap-1">
      {steps
        .filter((s) => s !== "complete")
        .map((step, i) => {
          const isCompleted = i < currentIdx;
          const isCurrent = step === currentStep;
          return (
            <div key={step} className="flex flex-1 flex-col items-center gap-1">
              <div
                className={`flex h-7 w-7 items-center justify-center rounded-full text-xs font-semibold transition-all ${
                  isCompleted
                    ? "bg-[#2d7a4f] text-white"
                    : isCurrent
                      ? "bg-[#c27d0e] text-white shadow-sm"
                      : "bg-[#e0d8ca] text-[#8c7e6e]"
                }`}
              >
                {isCompleted ? (
                  <svg
                    className="h-3.5 w-3.5"
                    viewBox="0 0 20 20"
                    fill="currentColor"
                  >
                    <path
                      fillRule="evenodd"
                      d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z"
                      clipRule="evenodd"
                    />
                  </svg>
                ) : (
                  i + 1
                )}
              </div>
              <span
                className={`text-[10px] font-medium ${
                  isCurrent ? "text-[#2c2316]" : "text-[#b0a494]"
                }`}
              >
                {STEP_LABELS[step]}
              </span>
            </div>
          );
        })}
    </div>
  );
}

export function WizardLayout({
  currentStep,
  path,
  children,
  onCancel,
  isCancelling,
  canCancel,
}: {
  currentStep: WizardStep;
  path: "full" | "has_hardware";
  children: React.ReactNode;
  onCancel?: () => void;
  isCancelling?: boolean;
  canCancel?: boolean;
}) {
  const steps = getStepsForPath(path);

  return (
    <div className="relative min-h-screen bg-[#f5f2ec] p-8">
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative mx-auto max-w-3xl">
        <div className="mb-6 flex items-start justify-between">
          <div>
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
          {canCancel && onCancel && (
            <button
              type="button"
              disabled={isCancelling}
              onClick={() => {
                if (
                  window.confirm(
                    "Cancel setup? Any sub-accounts created during this session will be removed.",
                  )
                ) {
                  onCancel();
                }
              }}
              className="rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1.5 text-sm font-medium text-[#8c7e6e] transition-colors hover:border-[#d4a0a0] hover:bg-[#fdf5f0] hover:text-[#b83d2e] disabled:opacity-50"
            >
              {isCancelling ? "Cancelling..." : "Cancel Setup"}
            </button>
          )}
        </div>

        {currentStep !== "complete" && (
          <ProgressBar steps={steps} currentStep={currentStep} />
        )}

        <div>{children}</div>
      </div>
    </div>
  );
}
