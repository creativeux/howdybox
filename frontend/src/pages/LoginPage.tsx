import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Field, Notice } from "../components/ui";
import { useAuth } from "../hooks/useAuth";
import { useAuthConfig } from "../hooks/useAuthConfig";
import { rememberReturnTo } from "../utils/returnTo";
import { SignedOutLayout } from "./SignedOutLayout";

const ERROR_MESSAGES: Record<string, string> = {
  oauth_denied: "Sign-in was cancelled or denied. Try again.",
  email_required:
    "That account has no email address. Sign in with a different account.",
  email_taken:
    "An account with this email already exists. Try signing in instead.",
  missing_code: "Sign-in didn't finish. Try again.",
  email_unverified:
    "Your Google account's email address isn't verified. Verify it with Google, then try again.",
  registration_closed:
    "Sign-up is by invitation only. Ask a household member to invite the email address you sign in with, then try again.",
};

export function LoginPage() {
  const { login, loginWithPassword } = useAuth();
  const { data: config } = useAuthConfig();
  const [searchParams] = useSearchParams();
  const error = searchParams.get("error");
  const next = searchParams.get("next");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function signInWith(provider: "google" | "facebook") {
    // The provider sends the person back to /auth/callback, not here, so the
    // page to return to is kept for that step.
    rememberReturnTo(next ?? "/");
    login(provider);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError("");
    setSubmitting(true);
    try {
      await loginWithPassword(email, password, next);
    } catch (err) {
      setFormError(
        err instanceof Error
          ? err.message
          : "We couldn't sign you in. Try again.",
      );
      setSubmitting(false);
    }
  }

  // While the config loads, or if it fails, render as open (today's page).
  const registrationOpen = config?.registration_open ?? true;

  const displayError =
    formError ||
    (error
      ? (ERROR_MESSAGES[error] ?? "Something went wrong signing in. Try again.")
      : null);

  return (
    <SignedOutLayout>
      <h1 className="fa-h1">Sign in to HowdyBox</h1>

      {displayError && <Notice tone="danger">{displayError}</Notice>}

      {(!config || config.password_auth_enabled) && (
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
          <Field
            label="Password"
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <Button type="submit" variant="primary" block disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </Button>
          <p className="fa-small" style={{ textAlign: "center" }}>
            <Link to="/forgot-password">Forgot password?</Link>
          </p>
        </form>
      )}

      {config && config.oauth_providers.length > 0 && (
        <>
          {config.password_auth_enabled && (
            <p className="fa-small" style={{ textAlign: "center" }}>
              or
            </p>
          )}
          {config.oauth_providers.includes("google") && (
            <Button block onClick={() => signInWith("google")}>
              Continue with Google
            </Button>
          )}
          {config.oauth_providers.includes("facebook") && (
            <Button block onClick={() => signInWith("facebook")}>
              Continue with Facebook
            </Button>
          )}
        </>
      )}

      <p style={{ textAlign: "center" }}>
        {registrationOpen ? (
          <>
            Don&apos;t have an account? <Link to="/register">Sign up</Link>
          </>
        ) : (
          <Link to="/register">Invited? Create your account</Link>
        )}
      </p>
    </SignedOutLayout>
  );
}
