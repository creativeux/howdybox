import { Button } from "../../../components/ui/Button";
import { CheckStep } from "../../../components/ui/CheckLine";
import { Notice } from "../../../components/ui/Notice";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import {
  useFixRegistrationInterval,
  useRegistrationIntervalStatus,
} from "../../../hooks/useRemediation";

/**
 * Checks the live registration interval and offers to shorten it.
 * `snapshotValue` is what the diagnostic saw, to point out a change since.
 */
export function RegistrationIntervalFix({
  snapshotValue,
}: {
  snapshotValue?: string;
}) {
  const status = useRegistrationIntervalStatus();
  const { fix, isPending, isSuccess, error, data, reset } =
    useFixRegistrationInterval();

  if (status.data && !status.data.needs_fix && !isSuccess) {
    return (
      <p>
        <StatusBadge tone="success">Already fixed</StatusBadge>{" "}
        <span className="fa-small">
          The interval is now{" "}
          <span className="hb-mono">{status.data.current_value}</span> seconds.
        </span>
      </p>
    );
  }

  if (isSuccess && data) {
    return (
      <p>
        <StatusBadge tone="success">Fixed</StatusBadge>{" "}
        <span className="fa-small">{data.detail}</span>
      </p>
    );
  }

  if (error) {
    return (
      <Notice
        tone="danger"
        title="The fix did not go through."
        action={
          <Button
            onClick={() => {
              reset();
              fix();
            }}
          >
            Try the fix again
          </Button>
        }
      >
        {error.message} Nothing was changed.
      </Notice>
    );
  }

  const current = status.data?.current_value;
  const hasDrifted = Boolean(
    snapshotValue && current && current !== snapshotValue,
  );

  return (
    <>
      <CheckStep>
        <b>Suggested fix:</b> Shorten the registration interval (how often the
        adapter renews its sign-in with the carrier) to the recommended value.
      </CheckStep>
      <Button
        block
        onClick={() => fix()}
        disabled={isPending || status.isLoading}
      >
        {isPending
          ? "Fixing…"
          : status.isLoading
            ? "Checking the current value…"
            : "Fix this for me"}
      </Button>
      {hasDrifted && (
        <p className="fa-small">
          The value changed from{" "}
          <span className="hb-mono">{snapshotValue}</span> to{" "}
          <span className="hb-mono">{current}</span> seconds since this
          diagnostic ran.
        </p>
      )}
    </>
  );
}
