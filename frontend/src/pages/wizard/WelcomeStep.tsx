import { useState } from "react";
import { useWizard } from "../../hooks/useWizard";
import type { WizardPath, WizardStatus } from "../../types/wizard";

const FULL_CHECKLIST = [
  "Connect your VoIP.ms account",
  "Set up the hardware (ATA + phone)",
  "Choose a phone number",
  "Create a phone account",
  "Configure the ATA device",
  "Set up E911 (emergency services)",
  "Make a test call",
];

const HAS_HARDWARE_CHECKLIST = [
  "Connect your VoIP.ms account",
  "Choose a phone number",
  "Create a phone account",
  "Configure the ATA device",
  "Set up E911 (emergency services)",
  "Make a test call",
];

export function WelcomeStep({ status }: { status: WizardStatus }) {
  const { startWizard, isStarting, markStepComplete } = useWizard();
  const [selectedPath, setSelectedPath] = useState<WizardPath>(
    status.path ?? "full",
  );

  const checklist =
    selectedPath === "full" ? FULL_CHECKLIST : HAS_HARDWARE_CHECKLIST;
  const isResuming = status.current_step !== "welcome";

  async function handleBegin() {
    if (isResuming) return;
    await startWizard(selectedPath);
    await markStepComplete("/api/v1/wizard/start");
    // The wizard start already creates the session; mark welcome complete
    // to advance to the next step
  }

  async function handleContinue() {
    await markStepComplete("/api/v1/wizard/hardware-complete");
  }

  return (
    <div className="space-y-6">
      {status.existing_phones.length > 0 && (
        <div className="rounded-2xl border-[1.5px] border-[#d4c5a0] bg-[#faf6eb] px-5 py-4">
          <p className="text-sm font-medium text-[#8c6d1f]">
            You have {status.existing_phones.length} phone
            {status.existing_phones.length > 1 ? "s" : ""} set up. This wizard
            will add another.
          </p>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <button
          type="button"
          onClick={() => setSelectedPath("full")}
          className={`hb-card rounded-2xl border-[1.5px] p-6 text-left transition-all ${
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
          className={`hb-card rounded-2xl border-[1.5px] p-6 text-left transition-all ${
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
            My ATA is connected — I just need to set up the phone service
          </p>
        </button>
      </div>

      <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            What we&apos;ll do
          </h3>
          <ul className="space-y-2">
            {checklist.map((item) => (
              <li
                key={item}
                className="flex items-center gap-2 text-sm text-[#2c2316]"
              >
                <div className="h-1.5 w-1.5 rounded-full bg-[#c27d0e]" />
                {item}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <button
        type="button"
        onClick={isResuming ? handleContinue : handleBegin}
        disabled={isStarting}
        className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
      >
        {isStarting ? "Starting..." : "Begin Setup"}
      </button>
    </div>
  );
}
