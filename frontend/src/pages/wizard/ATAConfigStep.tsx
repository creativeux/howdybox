import { useEffect, useState } from "react";
import {
  Button,
  Card,
  CopyButton,
  KeyValueRow,
  List,
  Notice,
  SectionLabel,
} from "../../components/ui";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useWizard } from "../../hooks/useWizard";
import { useWizardATA } from "../../hooks/useWizardATA";
import { ataSettings } from "./ataSettings";
import { StepSkeleton } from "./parts";

const INSTRUCTIONS = [
  "Find your HT801's IP address in your router's admin panel (look for MAC prefix 00:0B:82).",
  "Open the HT801 web interface in your browser (http://[device-ip]).",
  "Log in with the admin password (default: admin for HT801, or check the sticker for HT801 V2).",
  "Go to the FXS Port tab and enter the settings shown above.",
  "Change the admin password to something secure.",
  "Click Save and Apply, then Reboot.",
];

type CopyAllState = "idle" | "copied" | "failed";

const COPY_ALL_WORDS: Record<CopyAllState, string> = {
  idle: "Copy all",
  copied: "Copied",
  failed: "Couldn't copy",
};

/** Copies every setting as "label: value" lines and confirms in words. */
function CopyAllButton({ text }: { text: string }) {
  const [state, setState] = useState<CopyAllState>("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <Button
      variant="quiet"
      aria-label={state === "idle" ? "Copy all settings" : undefined}
      onClick={copy}
    >
      <span aria-live="polite">{COPY_ALL_WORDS[state]}</span>
    </Button>
  );
}

/**
 * Entering the line's settings in the adapter. Where the deployment does that
 * itself there are no settings to show, only the adapter to plug in.
 */
export function ATAConfigStep() {
  const { lineCredentialsManaged, isLoading } = useEditionContext();
  if (isLoading) {
    return <StepSkeleton label="Loading adapter settings" height={320} />;
  }
  return lineCredentialsManaged ? <ManagedAdapter /> : <AdapterSettingsList />;
}

function ManagedAdapter() {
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

  return (
    <>
      <h1 className="fa-h1-lg">Plug in your adapter</h1>
      <p className="fa-lead">
        Its settings are taken care of for you. Connect it to your router and
        your phone, then plug in its power.
      </p>
      <Button
        variant="primary"
        block
        onClick={handleComplete}
        disabled={isAdvancing}
      >
        {isAdvancing ? "Continuing…" : "It's plugged in"}
      </Button>
    </>
  );
}

function AdapterSettingsList() {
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

  if (isLoading) {
    return <StepSkeleton label="Loading adapter settings" height={320} />;
  }

  if (error || !config) {
    return (
      <>
        <h1 className="fa-h1-lg">Enter these settings in your adapter</h1>
        <Notice tone="danger" title="We couldn't load the adapter settings">
          Reload the page to try again.
        </Notice>
      </>
    );
  }

  const settings = ataSettings(config);

  return (
    <>
      <h1 className="fa-h1-lg">Enter these settings in your adapter</h1>
      <p className="fa-lead">
        These settings connect the adapter to your phone line. The names below
        match the adapter&apos;s own settings page, so you can copy each one
        across.
      </p>

      <div className="fa-line" style={{ justifyContent: "space-between" }}>
        <SectionLabel>Adapter settings</SectionLabel>
        <CopyAllButton
          text={settings
            .map(({ label, value }) => `${label}: ${value}`)
            .join("\n")}
        />
      </div>
      <List>
        {settings.map(({ label, value }) => (
          <KeyValueRow
            key={label}
            label={label}
            trailing={<CopyButton value={value} label={`Copy ${label}`} />}
          >
            <span className="hb-mono" style={{ overflowWrap: "anywhere" }}>
              {value}
            </span>
          </KeyValueRow>
        ))}
      </List>

      <SectionLabel>How to enter them</SectionLabel>
      <Card>
        <ol
          style={{
            margin: 0,
            paddingLeft: 20,
            listStyle: "decimal",
            display: "grid",
            gap: 8,
          }}
        >
          {INSTRUCTIONS.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </Card>

      <Button
        variant="primary"
        block
        onClick={handleComplete}
        disabled={isAdvancing}
      >
        {isAdvancing ? "Continuing…" : "I've entered the settings"}
      </Button>
    </>
  );
}
