import { useState } from "react";
import { Button, Icon } from "../../components/ui";
import { useWizard } from "../../hooks/useWizard";

const SECTIONS = [
  {
    title: "Equipment overview",
    content: `You'll need:\n• Grandstream HT801 adapter\n• A rotary or touch-tone phone\n• DialGizmo pulse-to-tone converter (for rotary phones only)\n• RJ11 phone cable\n• Ethernet cable`,
  },
  {
    title: "Network setup",
    content: `Connect the HT801 to your router with an Ethernet cable:\n\n1. Plug one end of the Ethernet cable into the HT801's INTERNET port\n2. Plug the other end into an available port on your router\n3. The HT801 will get an IP address automatically via DHCP`,
  },
  {
    title: "Phone connection",
    content: `Connection chain:\n\nHT801 (PHONE port) → RJ11 cable → DialGizmo → adapter → rotary phone\n\nFor touch-tone phones, connect directly:\nHT801 (PHONE port) → RJ11 cable → phone`,
  },
  {
    title: "Wiring guide (rotary phones)",
    content: `Important: Rotary phones need the yellow wire connected for the ringer to work.\n\nStandard RJ11 pinout:\n• Red wire: ring (audio)\n• Green wire: tip (audio)\n• Yellow wire: ringer\n• Black wire: not used\n\nMake sure all four wires are connected at both ends.`,
  },
  {
    title: "Power on",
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
    <>
      <h1 className="fa-h1-lg">Connect the adapter and the phone</h1>
      <p className="fa-lead">
        The adapter is the small box that links an old phone to your home
        internet. Work through these five parts, then come back here.
      </p>

      <div className="hb-card hb-list">
        {SECTIONS.map((section, i) => {
          const open = openSection === i;
          const panelId = `hardware-section-${i}`;
          return (
            <div
              key={section.title}
              className={i === 0 ? undefined : "border-t border-border"}
            >
              <button
                type="button"
                className="hb-row fa-rowlink"
                style={{
                  width: "100%",
                  border: 0,
                  background: "transparent",
                  font: "inherit",
                  textAlign: "left",
                }}
                aria-expanded={open}
                aria-controls={panelId}
                onClick={() => setOpenSection(open ? -1 : i)}
              >
                <span className="hb-grow">
                  <span className="hb-name">
                    {i + 1}. {section.title}
                  </span>
                </span>
                <Icon name={open ? "chevron-down" : "chevron-right"} />
              </button>
              {open && (
                <p
                  id={panelId}
                  className="hb-muted"
                  style={{
                    margin: 0,
                    padding: "0 16px 16px",
                    whiteSpace: "pre-line",
                  }}
                >
                  {section.content}
                </p>
              )}
            </div>
          );
        })}
      </div>

      <Button
        variant="primary"
        block
        onClick={handleComplete}
        disabled={isAdvancing}
      >
        {isAdvancing ? "Continuing…" : "I've completed this"}
      </Button>
      <Button
        variant="quiet"
        style={{ alignSelf: "center" }}
        onClick={handleComplete}
        disabled={isAdvancing}
      >
        My hardware is already connected
      </Button>
    </>
  );
}
