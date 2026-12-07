import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { useAuthConfig } from "../hooks/useAuthConfig";

const ERROR_MESSAGES: Record<string, string> = {
  oauth_denied: "Authentication was cancelled or denied.",
  email_required:
    "Your account does not have an email address. Please use a different account.",
  email_taken:
    "An account with this email already exists. Try signing in instead.",
  missing_code: "Authentication failed. Please try again.",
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

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError("");
    setSubmitting(true);
    try {
      await loginWithPassword(email, password);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Login failed. Please try again.",
      );
      setSubmitting(false);
    }
  }

  // While the config loads, or if it fails, render as open (today's page).
  const registrationOpen = config?.registration_open ?? true;

  const displayError =
    formError ||
    (error ? (ERROR_MESSAGES[error] ?? "An unexpected error occurred.") : null);

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#f5f2ec]">
      <div className="w-full max-w-sm rounded-2xl bg-white p-8 shadow-lg">
        <div className="mb-6 flex flex-col items-center gap-3">
          <img src="/dial-cherry.svg" alt="HowdyBox" className="h-12 w-12" />
          <h1 className="text-xl font-bold text-gray-900">
            Sign in to HowdyBox
          </h1>
        </div>

        {displayError && (
          <div className="mb-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
            {displayError}
          </div>
        )}

        {(!config || config.password_auth_enabled) && (
          <form onSubmit={handleSubmit} className="flex flex-col gap-3">
            <input
              type="email"
              placeholder="Email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm focus:border-gray-500 focus:outline-none"
            />
            <input
              type="password"
              placeholder="Password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              className="w-full rounded-lg border border-gray-300 px-4 py-2.5 text-sm focus:border-gray-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-gray-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-gray-800 disabled:opacity-50"
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>
        )}

        {config && config.oauth_providers.length > 0 && (
          <>
            <div className="my-4 flex items-center gap-3">
              <div className="h-px flex-1 bg-gray-200" />
              <span className="text-xs text-gray-400">or</span>
              <div className="h-px flex-1 bg-gray-200" />
            </div>

            <div className="flex flex-col gap-3">
              {config.oauth_providers.includes("google") && (
                <button
                  onClick={() => login("google")}
                  className="flex w-full items-center justify-center gap-2 rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:bg-gray-50"
                >
                  <svg className="h-5 w-5" viewBox="0 0 24 24">
                    <path
                      d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z"
                      fill="#4285F4"
                    />
                    <path
                      d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                      fill="#34A853"
                    />
                    <path
                      d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                      fill="#FBBC05"
                    />
                    <path
                      d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                      fill="#EA4335"
                    />
                  </svg>
                  Continue with Google
                </button>
              )}

              {config.oauth_providers.includes("facebook") && (
                <button
                  onClick={() => login("facebook")}
                  className="flex w-full items-center justify-center gap-2 rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:bg-gray-50"
                >
                  <svg className="h-5 w-5" viewBox="0 0 24 24" fill="#1877F2">
                    <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z" />
                  </svg>
                  Continue with Facebook
                </button>
              )}
            </div>
          </>
        )}

        <p className="mt-4 text-center text-sm text-gray-500">
          {registrationOpen ? (
            <>
              Don&apos;t have an account?{" "}
              <Link
                to="/register"
                className="font-medium text-gray-900 underline"
              >
                Sign up
              </Link>
            </>
          ) : (
            <Link
              to="/register"
              className="font-medium text-gray-900 underline"
            >
              Invited? Create your account
            </Link>
          )}
        </p>
      </div>
    </div>
  );
}
