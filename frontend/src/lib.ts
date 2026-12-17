/**
 * Library entry of the HowdyBox frontend (WS4 composition model).
 *
 * A managed-service app consumes this package as **source** (no built
 * library): it compiles these modules with its own, identical Vite toolchain,
 * adds this package's path to Tailwind's `@source` scan, imports
 * `howdybox-frontend/index.css`, and owns only its shell (router, signup,
 * its own provisioning step, extra pages). It mounts the same providers as
 * `App.tsx` (`QueryClientProvider` > `EditionProvider` > router >
 * `AuthProvider`) and renders `FamilyApp` behind `ProtectedRoute` for the
 * signed-in area, passing its own pieces through `slots`.
 *
 * The OSS app does not import this file, so `pnpm build` output for
 * self-hosters is unchanged. Exports here are the public surface; anything
 * not exported is internal.
 */

// --- API client (base fetch + error type) and generated types --------------
export { ApiError, apiFetch } from "./api/client";
export * from "./api/generated/models";
// `useAccount` keeps a hand-written mirror of this type (CD-007); the
// generated one is the public type.
export type { InviteResponse } from "./api/generated/models";

// --- Contexts (client state) ------------------------------------------------
export * from "./contexts/AuthContext";
export * from "./contexts/EditionContext";
export * from "./contexts/PhoneContext";

// --- Hooks (the only abstraction components consume) -----------------------
export * from "./hooks/queryKeys";
export * from "./hooks/useAccount";
export * from "./hooks/useAllowedContacts";
export * from "./hooks/useAuth";
export * from "./hooks/useAuthConfig";
export * from "./hooks/useBalance";
export * from "./hooks/useCallLog";
export * from "./hooks/useDIDs";
export * from "./hooks/useDiagnostics";
export * from "./hooks/useEdition";
export * from "./hooks/useEmailConfirmation";
export * from "./hooks/useEditionContext";
export * from "./hooks/useFragmentToken";
export * from "./hooks/useHasPhone";
export * from "./hooks/useHealth";
export * from "./hooks/useParentalControls";
export * from "./hooks/usePasswordReset";
export * from "./hooks/usePhoneHealth";
export * from "./hooks/usePhoneSchedule";
export * from "./hooks/useRemediation";
export * from "./hooks/useSelectedPhone";
export * from "./hooks/useSlow";
export * from "./hooks/useSnapshot";
export * from "./hooks/useSnapshots";
export * from "./hooks/useWizard";
export * from "./hooks/useWizardATA";
export * from "./hooks/useWizardAccount";
export * from "./hooks/useWizardE911";
export * from "./hooks/useWizardNumbers";
export * from "./hooks/useWizardRegistration";
export * from "./hooks/useWizardSubAccount";

// --- Layout and shared components -------------------------------------------
export * from "./components/CallRow";
export * from "./components/ProtectedRoute";
export * from "./components/SetupPrompt";

// --- The signed-in app, its shell and the design-system primitives ----------
export * from "./FamilyApp";
export * from "./components/shell/AppShell";
export * from "./components/shell/PhoneSwitcher";
export * from "./components/shell/TabBar";
export * from "./components/ui";

// --- Pages -------------------------------------------------------------------
export * from "./pages/AuthCallbackPage";
export * from "./pages/Calls";
export * from "./pages/ConfirmEmailPage";
export * from "./pages/ForgotPasswordPage";
export * from "./pages/Home";
export * from "./pages/LoginPage";
export * from "./pages/Controls";
export * from "./pages/RegisterPage";
export * from "./pages/ResetPasswordPage";
export * from "./pages/Settings";
export * from "./pages/settings/Account";
export * from "./pages/settings/Advanced";
export * from "./pages/settings/FamilySettings";
export * from "./pages/settings/Help";
export * from "./pages/settings/PhoneService";
export * from "./pages/settings/YourPhone";
export * from "./pages/SetupWizard";

// --- Setup-wizard steps (a managed app swaps the account step) --------------
export * from "./pages/wizard/ATAConfigStep";
export * from "./pages/wizard/AccountStep";
export * from "./pages/wizard/CompletionStep";
export * from "./pages/wizard/E911Step";
export * from "./pages/wizard/ExternalProvisioningStep";
export * from "./pages/wizard/HardwareStep";
export * from "./pages/wizard/NumberStep";
export * from "./pages/wizard/SubAccountStep";
export * from "./pages/wizard/TestCallStep";
export * from "./pages/wizard/WelcomeStep";
export * from "./pages/wizard/WizardLayout";
export * from "./pages/wizard/parts";

// --- Formatting ---------------------------------------------------------------
export { formatPhoneNumber } from "./utils/phone";
