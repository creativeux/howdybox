import { useState } from "react";
import { useWizard } from "../../hooks/useWizard";
import { useWizardATA } from "../../hooks/useWizardATA";

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          // Clipboard API unavailable (e.g., HTTP context)
        }
      }}
      className="rounded border border-[#e0d8ca] px-2 py-0.5 text-[11px] font-medium text-[#8c7e6e] hover:bg-[#f0ece4]"
    >
      {copied ? "Copied!" : "Copy"}
    </button>
  );
}

const INSTRUCTIONS = [
  "Find your HT801's IP address in your router's admin panel (look for MAC prefix 00:0B:82)",
  "Open the HT801 web interface in your browser (http://[device-ip])",
  "Login with the admin password (default: admin for HT801, or check the sticker for HT801 V2)",
  "Go to the FXS Port tab and enter the settings shown above",
  "Change the admin password to something secure",
  "Click Save and Apply, then Reboot",
];

export function ATAConfigStep() {
  const { config, isLoading, error } = useWizardATA();
  const { markStepComplete } = useWizard();
  const [isAdvancing, setIsAdvancing] = useState(false);

  async function handleComplete() {
    setIsAdvancing(true);
    try {
      await markStepComplete("/api/v1/wizard/ata-complete");
    } finally {
      setIsAdvancing(false);
    }
  }

  async function handleCopyAll() {
    if (!config) return;
    const text = [
      `Primary SIP Server: ${config.primary_sip_server}`,
      `SIP User ID: ${config.sip_user_id}`,
      `Authenticate ID: ${config.authenticate_id}`,
      `Authenticate Password: ${config.authenticate_password}`,
      `NAT Traversal: ${config.nat_traversal}`,
      `STUN Server: ${config.stun_server}`,
      `Use Random SIP Port: ${config.use_random_sip_port ? "Yes" : "No"}`,
      `Use Random RTP Port: ${config.use_random_rtp_port ? "Yes" : "No"}`,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // Clipboard API unavailable
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="h-12 animate-pulse rounded-lg bg-[#ece6da]/60"
          />
        ))}
      </div>
    );
  }

  if (error || !config) {
    return (
      <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-5 py-4">
        <p className="text-sm font-medium text-[#b83d2e]">
          Failed to load ATA configuration. Please go back and try again.
        </p>
      </div>
    );
  }

  const settings = [
    { label: "Primary SIP Server", value: config.primary_sip_server },
    { label: "SIP User ID", value: config.sip_user_id },
    { label: "Authenticate ID", value: config.authenticate_id },
    { label: "Authenticate Password", value: config.authenticate_password },
    { label: "NAT Traversal", value: config.nat_traversal },
    { label: "STUN Server", value: config.stun_server },
    {
      label: "Use Random SIP Port",
      value: config.use_random_sip_port ? "Yes" : "No",
    },
    {
      label: "Use Random RTP Port",
      value: config.use_random_rtp_port ? "Yes" : "No",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
              ATA Configuration
            </h3>
            <button
              type="button"
              onClick={handleCopyAll}
              className="rounded-lg border-[1.5px] border-[#e0d8ca] px-3 py-1.5 text-xs font-medium text-[#8c7e6e] hover:bg-[#f0ece4]"
            >
              Copy All
            </button>
          </div>

          <div className="divide-y divide-[#e0d8ca]">
            {settings.map(({ label, value }) => (
              <div
                key={label}
                className="flex items-center justify-between py-2.5"
              >
                <span className="text-sm text-[#8c7e6e]">{label}</span>
                <div className="flex items-center gap-2">
                  <code className="font-mono text-sm font-semibold text-[#2c2316]">
                    {value}
                  </code>
                  <CopyButton text={value} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Instructions
          </h3>
          <ol className="space-y-3">
            {INSTRUCTIONS.map((step, i) => (
              <li key={i} className="flex gap-3 text-sm text-[#2c2316]">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#f0ece4] text-[10px] font-bold text-[#8c7e6e]">
                  {i + 1}
                </span>
                {step}
              </li>
            ))}
          </ol>
        </div>
      </div>

      <button
        type="button"
        onClick={handleComplete}
        disabled={isAdvancing}
        className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
      >
        {isAdvancing ? "Continuing..." : "I've configured my ATA"}
      </button>
    </div>
  );
}
