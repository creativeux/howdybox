import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button, Field, Notice } from "../components/ui";
import { useFragmentToken } from "../hooks/useFragmentToken";
import {
  useCompletePasswordReset,
  useResetLink,
} from "../hooks/usePasswordReset";
import { SignedOutLayout } from "./SignedOutLayout";

/** Choose a new password with a one-time reset link. */
export function ResetPasswordPage() {
  // From `#token=…`; removed from the address bar once read.
  const token = useFragmentToken();
  const link = useResetLink(token);
  const { completeReset, isPending, error } = useCompletePasswordReset();

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [formError, setFormError] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError("");
    if (password.length < 8) {
      setFormError("Password must be at least 8 characters.");
      return;
    }
    if (new Set(password).size < 3) {
      setFormError("Password must contain at least 3 different characters.");
      return;
    }
    if (password !== confirmPassword) {
      setFormError("Passwords do not match.");
      return;
    }
    if (!token) return;
    completeReset({ token, password });
  }

  const broken = !token || link.isError;
  const shownError =
    formError ||
    (error
      ? error.message.startsWith("This reset link")
        ? error.message
        : "We couldn't change your password. Try again."
      : "");

  return (
    <SignedOutLayout>
      <h1 className="fa-h1">Choose a new password</h1>

      {broken && (
        <>
          <Notice tone="danger" title="This link doesn't work">
            It may have expired or already been used. Ask for a new one.
          </Notice>
          <p style={{ textAlign: "center" }}>
            <Link to="/forgot-password">Get a new link</Link>
          </p>
        </>
      )}

      {!broken && link.isLoading && <p className="hb-muted">Checking link…</p>}

      {!broken && link.data && (
        <>
          {shownError && <Notice tone="danger">{shownError}</Notice>}
          <form onSubmit={handleSubmit} className="fa-stack">
            <Field
              label="Email"
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              value={link.data.email}
              readOnly
            />
            <Field
              label="New password"
              id="new-password"
              name="new-password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              maxLength={72}
              help="At least 8 characters, with at least 3 different characters."
            />
            <Field
              label="Confirm new password"
              id="confirm-password"
              name="confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
            <Button type="submit" variant="primary" block disabled={isPending}>
              {isPending ? "Saving…" : "Save and sign in"}
            </Button>
          </form>
        </>
      )}

      <p style={{ textAlign: "center" }}>
        <Link to="/login">Back to sign in</Link>
      </p>
    </SignedOutLayout>
  );
}
