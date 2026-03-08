import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { exchangeCodeForToken } from "../api/auth";
import { ApiError } from "../api/client";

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
        // Full reload to re-initialize AuthProvider with new token
        window.location.href = "/";
      })
      .catch((err) => {
        const message =
          err instanceof ApiError
            ? err.message
            : "Authentication failed. Please check your connection and try again.";
        setError(message);
      });
  }, [searchParams, navigate]);

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f5f2ec]">
        <div className="w-full max-w-sm rounded-2xl bg-white p-8 text-center shadow-lg">
          <p className="mb-4 text-red-600">{error}</p>
          <a
            href="/login"
            className="text-sm font-medium text-blue-600 hover:underline"
          >
            Back to login
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#f5f2ec]">
      <div className="text-center">
        <div className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-gray-300 border-t-gray-900 mx-auto" />
        <p className="text-sm text-gray-600">Signing in...</p>
      </div>
    </div>
  );
}
