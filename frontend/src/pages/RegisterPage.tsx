import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button, Field, Notice } from "../components/ui";
import { useAuth } from "../hooks/useAuth";
import { useAuthConfig } from "../hooks/useAuthConfig";
import { SignedOutLayout } from "./SignedOutLayout";

export function RegisterPage() {
  const { register } = useAuth();
  const { data: config } = useAuthConfig();
  const registrationClosed = config?.registration_open === false;

  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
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

    setSubmitting(true);
    try {
      await register(email, password, name);
    } catch (err) {
      setFormError(
        err instanceof Error
          ? err.message
          : "We couldn't create your account. Try again.",
      );
      setSubmitting(false);
    }
  }

  return (
    <SignedOutLayout>
      <h1 className="fa-h1">Create an account</h1>

      {registrationClosed && (
        <Notice tone="warning">
          Sign-up is by invitation only. Use the email address a household
          member invited.
        </Notice>
      )}

      {formError && <Notice tone="danger">{formError}</Notice>}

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
          label="Name (optional)"
          id="name"
          name="name"
          type="text"
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <Field
          label="Password"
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
          label="Confirm password"
          id="confirm-password"
          name="confirm-password"
          type="password"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          required
        />
        <Button type="submit" variant="primary" block disabled={submitting}>
          {submitting ? "Creating account…" : "Create account"}
        </Button>
      </form>

      <p style={{ textAlign: "center" }}>
        Already have an account? <Link to="/login">Sign in</Link>
      </p>
    </SignedOutLayout>
  );
}
