import { createContext } from "react";

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  avatar_url: string;
  role: string;
  has_provider_connection: boolean;
  /** @deprecated Use `has_provider_connection` (always equal). */
  has_voipms_credentials: boolean;
  /** How this person can sign in: "password" and/or a sign-in provider. */
  sign_in_methods?: string[];
  /** The person confirmed their email address. Absent from an older server. */
  email_verified?: boolean;
  /** The household has a phone in service. Absent from an older server. */
  setup_complete?: boolean;
}

export interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (provider: "google" | "facebook") => void;
  /** Signs in, then goes to `next` if it is a page on this site, else Home. */
  loginWithPassword: (
    email: string,
    password: string,
    next?: string | null,
  ) => Promise<void>;
  register: (email: string, password: string, name: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
