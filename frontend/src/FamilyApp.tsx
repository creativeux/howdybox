import type { ComponentType, ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/shell/AppShell";
import { PhoneProvider } from "./contexts/PhoneContext";
import { useEditionContext } from "./hooks/useEditionContext";
import { CallLog } from "./pages/CallLog";
import { Dashboard } from "./pages/Dashboard";
import { Diagnostic } from "./pages/Diagnostic";
import { Family } from "./pages/Family";
import { ParentalControls } from "./pages/ParentalControls";
import { Settings } from "./pages/Settings";
import { SetupWizard } from "./pages/SetupWizard";

/** Places where an app built on this package supplies its own piece. */
export interface FamilyAppSlots {
  /**
   * The setup wizard's account step for a deployment that provisions the
   * provider account itself (any strategy other than BYO credentials).
   */
  accountStep?: ComponentType;
}

/** A screen that still lays itself out (not yet on the design system). */
function Legacy({ children }: { children: ReactNode }) {
  return <main className="min-w-0 flex-1">{children}</main>;
}

/** Whole-account diagnostics need a provider account of the household's own. */
function AdvancedRoute() {
  const { isDedicatedTenancy, isLoading } = useEditionContext();
  if (isLoading) return null;
  if (!isDedicatedTenancy) return <Navigate to="/settings" replace />;
  return (
    <Legacy>
      <Diagnostic />
    </Legacy>
  );
}

/**
 * The signed-in family app: shell, navigation and every route. Mount it
 * inside the providers `App.tsx` mounts, behind `ProtectedRoute`.
 */
export function FamilyApp({ slots = {} }: { slots?: FamilyAppSlots }) {
  return (
    <PhoneProvider>
      <AppShell>
        <Routes>
          <Route
            path="/"
            element={
              <Legacy>
                <Dashboard />
              </Legacy>
            }
          />
          <Route
            path="/calls"
            element={
              <Legacy>
                <CallLog />
              </Legacy>
            }
          />
          <Route
            path="/controls"
            element={
              <Legacy>
                <ParentalControls />
              </Legacy>
            }
          />
          <Route path="/settings" element={<Settings />} />
          <Route
            path="/settings/family"
            element={
              <Legacy>
                <Family />
              </Legacy>
            }
          />
          <Route path="/settings/help/advanced" element={<AdvancedRoute />} />
          <Route
            path="/setup"
            element={
              <Legacy>
                <SetupWizard externalProvisioningStep={slots.accountStep} />
              </Legacy>
            }
          />
          {/* Addresses from before Settings existed. */}
          <Route
            path="/diagnostic"
            element={<Navigate to="/settings/help/advanced" replace />}
          />
          <Route
            path="/family"
            element={<Navigate to="/settings/family" replace />}
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </PhoneProvider>
  );
}
