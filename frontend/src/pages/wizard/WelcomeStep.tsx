import { useState } from "react";
import {
  Button,
  Card,
  ChoiceGroup,
  Notice,
  SectionLabel,
  type Choice,
} from "../../components/ui";
import { useWizard } from "../../hooks/useWizard";
import type { WizardPath, WizardStatus, WizardStep } from "../../types/wizard";
import { getStepsForPath } from "../../utils/wizard";

const PATHS: readonly Choice<WizardPath>[] = [
  {
    value: "full",
    title: "Starting from scratch",
    description:
      "I need help connecting the adapter and the phone, and everything else.",
  },
  {
    value: "has_hardware",
    title: "I already have the hardware",
    description: "My adapter is connected. I just need the phone service.",
  },
];

/** What each step asks of the household, in the order setup takes them. */
const STEP_TASKS: Partial<Record<WizardStep, string>> = {
  account_connection: "Connect your phone service",
  hardware_guide: "Connect the adapter and the phone",
  sub_account: "Create a phone line",
  did_purchase: "Choose a phone number",
  ata_config: "Enter the settings in the adapter",
  e911_setup: "Add your 911 address",
  test_call: "Make a test call",
};

export interface PathChoiceProps {
  path: WizardPath;
  onPathChange: (path: WizardPath) => void;
  /** How many phones the household already has. */
  existingPhones?: number;
  onBegin: () => void;
  isStarting: boolean;
}

/** The first screen of setup: what the household has, and what comes next. */
export function PathChoice({
  path,
  onPathChange,
  existingPhones = 0,
  onBegin,
  isStarting,
}: PathChoiceProps) {
  const tasks = getStepsForPath(path)
    .map((step) => STEP_TASKS[step])
    .filter((task): task is string => !!task);

  return (
    <>
      <h1 className="fa-h1-lg">What do you have so far?</h1>
      <p className="fa-lead">
        We&apos;ll walk you through setup one step at a time. Tell us where
        you&apos;re starting so we only show the steps you need.
      </p>

      {existingPhones > 0 && (
        <Notice>
          You have {existingPhones} phone{existingPhones > 1 ? "s" : ""} set up.
          This will add another.
        </Notice>
      )}

      <ChoiceGroup
        label="What do you have so far?"
        choices={PATHS}
        value={path}
        onChange={onPathChange}
        disabled={isStarting}
      />

      <SectionLabel>What we&apos;ll do</SectionLabel>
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
          {tasks.map((task) => (
            <li key={task}>{task}</li>
          ))}
        </ol>
      </Card>

      <Button variant="primary" block onClick={onBegin} disabled={isStarting}>
        {isStarting ? "Starting…" : "Begin setup"}
      </Button>
    </>
  );
}

export function WelcomeStep({ status }: { status: WizardStatus }) {
  const { startWizard, isStarting } = useWizard();
  const [selectedPath, setSelectedPath] = useState<WizardPath>(
    status.path ?? "full",
  );

  return (
    <PathChoice
      path={selectedPath}
      onPathChange={setSelectedPath}
      existingPhones={status.existing_phones.length}
      onBegin={() => startWizard(selectedPath)}
      isStarting={isStarting}
    />
  );
}
