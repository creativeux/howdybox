import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button, Field, Notice } from "../components/ui";
import { useAuthConfig } from "../hooks/useAuthConfig";
import { useForgotPassword } from "../hooks/usePasswordReset";
import { SignedOutLayout } from "./SignedOutLayout";

/** How to get a new password: by email when this HowdyBox can send it,
 * otherwise from another member of the family. */
export function ForgotPasswordPage() {
  const { data: config, isLoading } = useAuthConfig();
  const { requestReset, isPending, isSuccess, error } = useForgotPassword();
  const [email, setEmail] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    requestReset(email.trim());
  }

  const byEmail = config?.password_reset_email === true;

  return (
    <SignedOutLayout>
      <h1 className="fa-h1">Forgot your password?</h1>

      {isLoading && <p className="hb-muted">Loading…</p>}

      {!isLoading && byEmail && isSuccess && (
        <Notice tone="success" title="Check your email">
          If that address is confirmed, we&apos;ve sent it a link to choose a
          new password. The link works for 1 hour. If nothing arrives, check
          your spam folder. Otherwise, ask another member of your family to make
          you a reset link.
        </Notice>
      )}

      {!isLoading && byEmail && !isSuccess && (
        <>
          <p>
            Enter the email address you sign in with. If you&apos;ve confirmed
            it, we&apos;ll send you a link to choose a new password.
          </p>
          {error && (
            <Notice tone="danger">
              {error.message || "We couldn't send the link. Try again."}
            </Notice>
          )}
          <form onSubmit={handleSubmit} className="fa-stack">
            <Field
              label="Email"
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <Button type="submit" variant="primary" block disabled={isPending}>
              {isPending ? "Sending…" : "Send reset link"}
            </Button>
          </form>
        </>
      )}

      {!isLoading && !byEmail && (
        <Notice title="Ask someone in your family">
          Another member of your family can make a reset link for you. They open
          Settings, then Family, and choose Reset link next to your name. If no
          one else in your family has an account, ask whoever set up HowdyBox.
        </Notice>
      )}

      {config && config.oauth_providers.length > 0 && (
        <p className="hb-muted">
          If you sign in with Google or Facebook, you don&apos;t have a HowdyBox
          password. Use that button on the sign-in page.
        </p>
      )}

      <p style={{ textAlign: "center" }}>
        <Link to="/login">Back to sign in</Link>
      </p>
    </SignedOutLayout>
  );
}
