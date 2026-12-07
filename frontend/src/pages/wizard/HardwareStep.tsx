import { useState } from "react";
import { useWizard } from "../../hooks/useWizard";

const SECTIONS = [
  {
    title: "Equipment Overview",
    content: `You'll need:\n• Grandstream HT801 ATA (analog telephone adapter)\n• A rotary or touch-tone phone\n• DialGizmo pulse-to-tone converter (for rotary phones only)\n• RJ11 phone cable\n• Ethernet cable`,
  },
  {
    title: "Network Setup",
    content: `Connect the HT801 to your router with an Ethernet cable:\n\n1. Plug one end of the Ethernet cable into the HT801's INTERNET port\n2. Plug the other end into an available port on your router\n3. The HT801 will get an IP address automatically via DHCP`,
  },
  {
    title: "Phone Connection",
    content: `Connection chain:\n\nHT801 (PHONE port) → RJ11 cable → DialGizmo → adapter → rotary phone\n\nFor touch-tone phones, connect directly:\nHT801 (PHONE port) → RJ11 cable → phone`,
  },
  {
    title: "Wiring Guide (Rotary Phones)",
    content: `Important: Rotary phones need the yellow wire connected for the ringer to work.\n\nStandard RJ11 pinout:\n• Red wire: ring (audio)\n• Green wire: tip (audio)\n• Yellow wire: ringer\n• Black wire: not used\n\nMake sure all four wires are connected at both ends.`,
  },
  {
    title: "Power On",
    content: `1. Connect the HT801 power adapter\n2. Wait for the POWER LED to be solid green\n3. The INTERNET LED should blink and then go solid green\n4. The PHONE LED will light up after configuration\n\nIf the INTERNET LED doesn't go solid, check your Ethernet connection.`,
  },
];

export function HardwareStep() {
  const { markStepComplete } = useWizard();
  const [openSection, setOpenSection] = useState(0);
  const [isAdvancing, setIsAdvancing] = useState(false);

  async function handleComplete() {
    setIsAdvancing(true);
    try {
      await markStepComplete("/api/v1/wizard/hardware-complete");
    } finally {
      setIsAdvancing(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="divide-y divide-[#e0d8ca]">
          {SECTIONS.map((section, i) => (
            <div key={section.title}>
              <button
                type="button"
                onClick={() => setOpenSection(openSection === i ? -1 : i)}
                className="flex w-full items-center justify-between px-6 py-4 text-left"
              >
                <span className="text-sm font-semibold text-[#2c2316]">
                  {i + 1}. {section.title}
                </span>
                <svg
                  className={`h-4 w-4 text-[#8c7e6e] transition-transform ${openSection === i ? "rotate-180" : ""}`}
                  viewBox="0 0 20 20"
                  fill="currentColor"
                >
                  <path
                    fillRule="evenodd"
                    d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z"
                    clipRule="evenodd"
                  />
                </svg>
              </button>
              {openSection === i && (
                <div className="px-6 pb-4">
                  <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-[#8c7e6e]">
                    {section.content}
                  </pre>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      <button
        type="button"
        onClick={handleComplete}
        disabled={isAdvancing}
        className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
      >
        {isAdvancing ? "Continuing..." : "I've completed this"}
      </button>

      <button
        type="button"
        onClick={handleComplete}
        disabled={isAdvancing}
        className="w-full text-center text-xs text-[#8c7e6e] hover:text-[#2c2316]"
      >
        My hardware is already connected &rarr;
      </button>
    </div>
  );
}
