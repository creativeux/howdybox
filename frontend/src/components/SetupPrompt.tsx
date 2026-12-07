import { useWizard } from "../hooks/useWizard";
import { wizardProgress } from "../utils/wizard";
import { ButtonLink } from "./ui/Button";
import { Icon } from "./ui/Icon";
import { IconDisc } from "./ui/ListRow";
import { Stepper } from "./ui/Stepper";

/**
 * Shown in place of a screen until a phone is set up: where setup stands and
 * the one way forward.
 */
export function SetupPrompt() {
  const { status } = useWizard();
  const progress = status
    ? wizardProgress(status.path, status.current_step)
    : null;

  return (
    <>
      <div className="hb-card hb-empty" style={{ padding: "32px 20px" }}>
        <IconDisc>
          <Icon name="dial" size={28} />
        </IconDisc>
        <h1 className="fa-h1" style={{ margin: "12px 0 8px" }}>
          {progress ? "Your phone is almost ready" : "Let's set up your phone"}
        </h1>
        <p>
          {progress
            ? `You're on step ${progress.current} of ${progress.total}. Pick up where you left off.`
            : "We'll walk you through it one step at a time."}
        </p>
        {progress && (
          <div style={{ textAlign: "left", marginBottom: 20 }}>
            <Stepper {...progress} />
          </div>
        )}
        <ButtonLink to="/setup" variant="primary" block>
          {progress ? "Continue setup" : "Start setup"}
        </ButtonLink>
      </div>
      <p className="fa-small" style={{ textAlign: "center" }}>
        Calls and Controls fill in once the phone is set up.
      </p>
    </>
  );
}
