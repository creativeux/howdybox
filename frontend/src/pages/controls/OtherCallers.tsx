import { useState } from "react";
import { SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { useSetAllowAllCallers } from "../../hooks/useParentalControls";
import { SaveNote } from "./SaveNote";
import { SwitchCard } from "./SwitchCard";
import { useSavedSetting } from "./useSavedSetting";

/** Whether callers who are not on the list can ring the phone. */
export function OtherCallers({
  did,
  allowAll,
  className,
}: {
  did: string;
  allowAll: boolean;
  className?: string;
}) {
  const { setAllowAllCallers } = useSetAllowAllCallers(did);
  const setting = useSavedSetting(allowAll, setAllowAllCallers);
  const [asking, setAsking] = useState(false);

  return (
    <section className={`fa-stack ${className ?? ""}`}>
      <SectionLabel>Other callers</SectionLabel>
      <SwitchCard
        label="Let other callers through"
        checked={setting.value}
        onChange={(next) => (next ? setAsking(true) : setting.change(false))}
        description={
          <>
            {setting.value
              ? "Anyone can ring the phone during your set hours."
              : "Callers who aren't on your list go to voicemail."}{" "}
            <SaveNote
              state={setting.state}
              error="We couldn't save that, so it's back to how it was. Try again in a moment."
            />
          </>
        }
      />
      {asking && (
        <ConfirmDialog
          title="Let all callers through?"
          confirmLabel="Let them through"
          tone="danger"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            setting.change(true);
          }}
        >
          <p>What will change:</p>
          <ul>
            <li>
              Anyone who has the number can ring the phone, not only the people
              on your list.
            </li>
            <li>Your set hours still apply.</li>
            <li>You can turn this off again at any time.</li>
          </ul>
        </ConfirmDialog>
      )}
    </section>
  );
}
