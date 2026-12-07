import { SectionLabel } from "../../components/ui/Card";
import { useSetLockInternational } from "../../hooks/useParentalControls";
import { SaveNote } from "./SaveNote";
import { SwitchCard } from "./SwitchCard";
import { useSavedSetting } from "./useSavedSetting";

/** Whether the phone can call outside the US and Canada. */
export function InternationalCalls({
  did,
  locked,
  className,
}: {
  did: string;
  /** The saved setting: true when international calls are blocked. */
  locked: boolean;
  className?: string;
}) {
  const { setLockInternational } = useSetLockInternational(did);
  // The switch reads "allowed", the opposite of the saved "locked".
  const allowed = useSavedSetting(!locked, (allow, options) =>
    setLockInternational(!allow, options),
  );

  return (
    <section className={`fa-stack ${className ?? ""}`}>
      <SectionLabel>International calls</SectionLabel>
      <SwitchCard
        label="International calls"
        checked={allowed.value}
        onChange={allowed.change}
        description={
          <>
            {allowed.value
              ? "The phone can call numbers outside the US and Canada. Standard per-minute rates apply."
              : "The phone can't call numbers outside the US and Canada."}{" "}
            <SaveNote
              state={allowed.state}
              error="We couldn't save that, so it's back to how it was. Try again in a moment."
            />
          </>
        }
      />
    </section>
  );
}
