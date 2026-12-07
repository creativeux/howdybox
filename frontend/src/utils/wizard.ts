import type { WizardStep } from "../types/wizard";

const FULL_STEPS: WizardStep[] = [
  "welcome",
  "account_connection",
  "hardware_guide",
  "sub_account",
  "did_purchase",
  "ata_config",
  "e911_setup",
  "test_call",
  "complete",
];

const HAS_HARDWARE_STEPS: WizardStep[] = [
  "welcome",
  "account_connection",
  "sub_account",
  "did_purchase",
  "ata_config",
  "e911_setup",
  "test_call",
  "complete",
];

export function getStepsForPath(path: "full" | "has_hardware"): WizardStep[] {
  return path === "full" ? FULL_STEPS : HAS_HARDWARE_STEPS;
}

/** What each setup step is called in the app. */
export const WIZARD_STEP_NAMES: Record<WizardStep, string> = {
  welcome: "Welcome",
  account_connection: "Account",
  hardware_guide: "Hardware",
  sub_account: "Phone line",
  did_purchase: "Number",
  ata_config: "Adapter",
  e911_setup: "911 address",
  test_call: "Test call",
  complete: "Done",
};

/** Where a step sits in its path: position, name and the step after it. */
export function wizardProgress(
  path: "full" | "has_hardware",
  step: WizardStep,
): { total: number; current: number; label: string; nextLabel?: string } {
  const steps = getStepsForPath(path);
  const index = Math.max(steps.indexOf(step), 0);
  const next = steps[index + 1];
  return {
    total: steps.length,
    current: index + 1,
    label: WIZARD_STEP_NAMES[steps[index]],
    nextLabel: next ? WIZARD_STEP_NAMES[next] : undefined,
  };
}
