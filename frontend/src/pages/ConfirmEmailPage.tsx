import { Link } from "react-router-dom";
import { Button, Notice } from "../components/ui";
import { useConfirmEmail } from "../hooks/useEmailConfirmation";
import { useFragmentToken } from "../hooks/useFragmentToken";
import { SignedOutLayout } from "./SignedOutLayout";

/**
 * Confirm an email address with a one-time link, as soon as the page opens.
 * A mail scanner that opens links may get there first; the server then
 * still answers "confirmed" for that address, so the person sees success
 * rather than a used link.
 */
export function ConfirmEmailPage() {
  // From `#token=…`; removed from the address bar once read.
  const token = useFragmentToken();
  const { isSuccess, isError, linkInvalid, retry } = useConfirmEmail(token);

  const broken = !token || linkInvalid;
  const failed = isError && !linkInvalid;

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

      {broken && (
        <Notice tone="danger" title="This link doesn't work">
          It may have expired. Sign in and ask for a new one in Settings, under
          Your account.
        </Notice>
      )}

      {failed && token && (
        <>
          <Notice tone="danger" title="We couldn't confirm your email">
            Check your connection and try again. Your link still works.
          </Notice>
          <Button variant="primary" block onClick={retry}>
            Try again
          </Button>
        </>
      )}

      {token && !isSuccess && !isError && (
        <p role="status">Confirming your email…</p>
      )}

      {!isSuccess && (
        <p style={{ textAlign: "center" }}>
          <Link to="/login">Go to sign in</Link>
        </p>
      )}
    </SignedOutLayout>
  );
}
