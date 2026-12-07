import type {
  AuthContextValue,
  AuthUser,
} from "../contexts/auth-context-value";

export const TEST_USER: AuthUser = {
  id: "1",
  email: "sam@example.com",
  name: "Sam Rivera",
  avatar_url: "",
  role: "owner",
  has_provider_connection: true,
  has_voipms_credentials: true,
};

/** A signed-in auth context value; override any field. */
export function testAuth(
  overrides: Partial<AuthContextValue> = {},
): AuthContextValue {
  return {
    user: TEST_USER,
    isLoading: false,
    isAuthenticated: true,
    login: () => {},
    loginWithPassword: async () => {},
    register: async () => {},
    logout: () => {},
    refreshUser: async () => {},
    ...overrides,
  };
}
