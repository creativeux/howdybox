import { useEffect, useState } from "react";
import { fetchAuthConfig, type AuthConfig } from "../api/auth";

export function useAuthConfig() {
  const [data, setData] = useState<AuthConfig | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    fetchAuthConfig()
      .then((config) => {
        if (!cancelled) setData(config);
      })
      .catch(() => {
        // Fall back to password-only if config fetch fails
        if (!cancelled)
          setData({ password_auth_enabled: true, oauth_providers: [] });
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { data, isLoading };
}
