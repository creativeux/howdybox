import { Link } from "react-router-dom";
import { Button, Notice } from "../components/ui";
import { useConfirmEmail } from "../hooks/useEmailConfirmation";
import { useFragmentToken } from "../hooks/useFragmentToken";
import { SignedOutLayout } from "./SignedOutLayout";

/**
 * Confirm an email address with a one-time link. The person presses a
 * button rather than the page confirming on load, so a mail scanner that
 * opens links doesn't use it up.
 */
export function ConfirmEmailPage() {
  // From `#token=…`; removed from the address bar once read.
  const token = useFragmentToken();
  const { confirm, isPending, isSuccess, isError } = useConfirmEmail();

  return (
    <SignedOutLayout>
      <h1 className="fa-h1">Confirm your email</h1>

      {isSuccess && (
        <>
          <Notice tone="success" title="Your email is confirmed">
            If you ever forget your password, we can email you a link to choose
            a new one.
          </Notice>
          <p style={{ textAlign: "center" }}>
            <Link to="/">Go to HowdyBox</Link>
          </p>
        </>
      )}

      {(!token || isError) && (
        <Notice tone="danger" title="This link doesn't work">
          It may have expired or already been used. Sign in and ask for a new
          one in Settings, under Your account.
        </Notice>
      )}

      {token && !isSuccess && !isError && (
        <>
          <p>Confirm that this is your email address for HowdyBox.</p>
          <Button
            variant="primary"
            block
            disabled={isPending}
            onClick={() => confirm(token)}
          >
            {isPending ? "Confirming…" : "Confirm my email"}
          </Button>
        </>
      )}

      {!isSuccess && (
        <p style={{ textAlign: "center" }}>
          <Link to="/login">Go to sign in</Link>
        </p>
      )}
    </SignedOutLayout>
  );
}
