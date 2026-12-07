import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { exchangeCodeForToken } from "../api/auth";
import { ApiError } from "../api/client";
import { Notice } from "../components/ui";
import { takeReturnTo } from "../utils/returnTo";
import { SignedOutLayout } from "./SignedOutLayout";

export function AuthCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const exchanged = useRef(false);

  useEffect(() => {
    if (exchanged.current) return;
    exchanged.current = true;

    const code = searchParams.get("code");
    if (!code) {
      navigate("/login?error=missing_code", { replace: true });
      return;
    }

    exchangeCodeForToken(code)
      .then(() => {
        // Full reload to re-initialize AuthProvider with new token, on the
        // page the person was going to before signing in.
        window.location.href = takeReturnTo();
      })
      .catch((err) => {
        const message =
          err instanceof ApiError
            ? err.message
            : "Sign-in didn't finish. Check your connection and try again.";
        setError(message);
      });
  }, [searchParams, navigate]);

  if (error) {
    return (
      <SignedOutLayout>
        <h1 className="fa-h1">We couldn&apos;t sign you in</h1>
        <Notice tone="danger">{error}</Notice>
        <p style={{ textAlign: "center" }}>
          <a href="/login">Back to sign in</a>
        </p>
      </SignedOutLayout>
    );
  }

  return (
    <SignedOutLayout>
      <div
        role="status"
        className="fa-line"
        style={{ justifyContent: "center" }}
      >
        <span
          aria-hidden="true"
          className="h-5 w-5 animate-spin rounded-full border-2 border-border border-t-primary"
        />
        Signing in…
      </div>
    </SignedOutLayout>
  );
}
