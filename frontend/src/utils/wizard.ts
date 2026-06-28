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
