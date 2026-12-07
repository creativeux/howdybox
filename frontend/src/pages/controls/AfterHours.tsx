import { SectionLabel } from "../../components/ui/Card";
import { ChoiceGroup } from "../../components/ui/ChoiceCard";
import { useSetAfterHoursAction } from "../../hooks/useParentalControls";
import { SaveNote } from "./SaveNote";
import { useSavedSetting } from "./useSavedSetting";

type AfterHoursAction = "voicemail" | "busy";

const CHOICES = [
  {
    value: "voicemail",
    title: "Voicemail",
    description: "Callers can leave a message.",
  },
  {
    value: "busy",
    title: "Busy signal",
    description: "Callers hear a busy tone and can try again later.",
  },
] as const;

/** What a caller hears outside the hours the phone rings. */
export function AfterHours({
  did,
  action,
}: {
  did: string;
  action: AfterHoursAction;
}) {
  const { setAfterHoursAction } = useSetAfterHoursAction(did);
  const setting = useSavedSetting<AfterHoursAction>(
    action,
    setAfterHoursAction,
  );

  return (
    <section className="fa-stack">
      <SectionLabel>Outside those hours</SectionLabel>
      <ChoiceGroup
        label="What a caller hears after hours"
        choices={CHOICES}
        value={setting.value}
        onChange={(next) => {
          if (next !== setting.value) setting.change(next);
        }}
      />
      {(setting.state === "saved" || setting.state === "failed") && (
        <p className="fa-small">
          <SaveNote
            state={setting.state}
            error="We couldn't save that, so it's back to how it was. Try again in a moment."
          />
        </p>
      )}
    </section>
  );
}
