import type { WizardStep } from "../types/wizard";

export function getStepPath(step: WizardStep): string {
  const map: Record<WizardStep, string> = {
    welcome: "/setup/welcome",
    account_connection: "/setup/account",
    hardware_guide: "/setup/hardware",
    did_purchase: "/setup/number",
    sub_account: "/setup/sub-account",
    ata_config: "/setup/ata-config",
    e911_setup: "/setup/e911",
    test_call: "/setup/test-call",
    complete: "/setup/complete",
  };
  return map[step];
}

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
