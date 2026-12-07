import { useState } from "react";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import {
  useDisableControls,
  useEnableControls,
} from "../../hooks/useParentalControls";
import { SaveNote } from "./SaveNote";
import { SwitchCard } from "./SwitchCard";
import { useSavedSetting } from "./useSavedSetting";

/** Turns every rule on this screen on or off at once. */
export function ControlsSwitch({
  did,
  enabled,
}: {
  did: string;
  enabled: boolean;
}) {
  const { enable } = useEnableControls(did);
  const { disable } = useDisableControls(did);
  const setting = useSavedSetting(enabled, (next, options) =>
    next ? enable({}, options) : disable(undefined, options),
  );
  const [asking, setAsking] = useState(false);

  return (
    <>
      <SwitchCard
        label="Use controls"
        checked={setting.value}
        onChange={(next) => (next ? setting.change(true) : setAsking(true))}
        description={
          <>
            {setting.value
              ? "The rules below decide who can call and when."
              : "Controls are off. Anyone can call at any hour."}{" "}
            <SaveNote
              state={setting.state}
              error="We couldn't save that, so it's back to how it was. Try again in a moment."
            />
          </>
        }
      />
      {asking && (
        <ConfirmDialog
          title="Turn off controls?"
          confirmLabel="Turn off"
          tone="danger"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            setting.change(false);
          }}
        >
          <p>What will change:</p>
          <ul>
            <li>Anyone can call the phone, at any hour.</li>
            <li>Your list and your hours are kept for when you turn it on.</li>
            <li>911 always works.</li>
          </ul>
        </ConfirmDialog>
      )}
    </>
  );
}
