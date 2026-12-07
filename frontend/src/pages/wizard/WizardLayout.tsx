import { useState, type ReactNode } from "react";
import { Button, ConfirmDialog, Stepper } from "../../components/ui";
import type { WizardPath, WizardStep } from "../../types/wizard";
import { wizardProgress } from "../../utils/wizard";

export interface WizardLayoutProps {
  currentStep: WizardStep;
  path: WizardPath;
  children: ReactNode;
  onCancel?: () => void;
  isCancelling?: boolean;
  canCancel?: boolean;
}

/**
 * The frame of one setup step: where the step sits in setup, the step, and a
 * way to cancel setup while that is still possible. The app shell supplies
 * the header.
 */
export function WizardLayout({
  currentStep,
  path,
  children,
  onCancel,
  isCancelling = false,
  canCancel = false,
}: WizardLayoutProps) {
  const [confirming, setConfirming] = useState(false);

  return (
    <main className="fa-main fa-main-narrow" style={{ gap: 20 }}>
      {currentStep !== "complete" && (
        <Stepper {...wizardProgress(path, currentStep)} />
      )}

      {children}

      {canCancel && onCancel && (
        <Button
          variant="quiet"
          style={{ alignSelf: "center" }}
          disabled={isCancelling}
          onClick={() => setConfirming(true)}
        >
          {isCancelling ? "Cancelling…" : "Cancel setup"}
        </Button>
      )}

      {confirming && onCancel && (
        <ConfirmDialog
          title="Cancel setup?"
          confirmLabel="Cancel setup"
          cancelLabel="Keep going"
          tone="danger"
          onConfirm={() => {
            setConfirming(false);
            onCancel();
          }}
          onCancel={() => setConfirming(false)}
        >
          <p>
            Your progress will be discarded. Any phone line created during this
            setup will be removed.
          </p>
        </ConfirmDialog>
      )}
    </main>
  );
}
