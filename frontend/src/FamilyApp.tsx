import type { ComponentType } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/shell/AppShell";
import { PhoneProvider } from "./contexts/PhoneContext";
import { useEditionContext } from "./hooks/useEditionContext";
import { useHasPhone } from "./hooks/useHasPhone";
import { Calls } from "./pages/Calls";
import { Home } from "./pages/Home";
import { Controls } from "./pages/Controls";
import { Settings } from "./pages/Settings";
import { Account } from "./pages/settings/Account";
import { Advanced } from "./pages/settings/Advanced";
import { FamilySettings } from "./pages/settings/FamilySettings";
import { Help } from "./pages/settings/Help";
import { PhoneService } from "./pages/settings/PhoneService";
import { YourPhone } from "./pages/settings/YourPhone";
import { SetupDone, SetupWizard } from "./pages/SetupWizard";

/** Places where an app built on this package supplies its own piece. */
export interface FamilyAppSlots {
  /**
   * The setup wizard's account step for a deployment that provisions the
   * provider account itself (any strategy other than BYO credentials).
   */
  accountStep?: ComponentType;
  /**
   * Settings > Phone service for a household whose provider account is
   * provided for it (shared tenancy). Never shown with a dedicated account.
   */
  servicePanel?: ComponentType;
  /**
   * How to get help, shown under Settings > Help and troubleshooting where
   * the household cannot fix things itself (shared tenancy).
   */
  supportPanel?: ComponentType;
  /**
   * The deployment's own setup, in place of core's wizard at `/setup`. It
   * drives the same wizard session (`useWizard`) and can reuse core's step
   * screens. `accountStep` is then unused.
   */
  setup?: ComponentType;
  /**
   * What Home shows while the household has no phone. Nothing else in the app
   * has anything to show then, so Calls and Controls lead to Home and the
   * navigation is left out.
   */
  setupPrompt?: ComponentType;
}

/**
 * Whole-account diagnostics need a provider account of the household's own,
 * and show its line credentials.
 */
function AdvancedRoute() {
  const { isDedicatedTenancy, lineCredentialsManaged, isLoading } =
    useEditionContext();
  if (isLoading) return null;
  if (!isDedicatedTenancy || lineCredentialsManaged)
    return <Navigate to="/settings" replace />;
  return <Advanced />;
}

/**
 * The signed-in family app: shell, navigation and every route. Mount it
 * inside the providers `App.tsx` mounts, behind `ProtectedRoute`.
 */
export function FamilyApp({ slots = {} }: { slots?: FamilyAppSlots }) {
  return (
    <PhoneProvider>
      <FamilyRoutes slots={slots} />
    </PhoneProvider>
  );
}

function FamilyRoutes({ slots }: { slots: FamilyAppSlots }) {
  const hasPhone = useHasPhone();
  const onlyHome = slots.setupPrompt !== undefined && hasPhone === false;
  const home = <Navigate to="/" replace />;
  const Setup = slots.setup;
  return (
    <AppShell navigation={!onlyHome}>
      <Routes>
        <Route path="/" element={<Home setupPrompt={slots.setupPrompt} />} />
        <Route path="/calls" element={onlyHome ? home : <Calls />} />
        <Route path="/controls" element={onlyHome ? home : <Controls />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/settings/phone" element={<YourPhone />} />
        <Route path="/settings/family" element={<FamilySettings />} />
        <Route path="/settings/account" element={<Account />} />
        <Route
          path="/settings/service"
          element={<PhoneService servicePanel={slots.servicePanel} />}
        />
        <Route
          path="/settings/help"
          element={<Help supportPanel={slots.supportPanel} />}
        />
        <Route path="/settings/help/advanced" element={<AdvancedRoute />} />
        <Route
          path="/setup"
          element={
            Setup ? (
              <Setup />
            ) : (
              <SetupWizard externalProvisioningStep={slots.accountStep} />
            )
          }
        />
        <Route path="/setup/done" element={<SetupDone />} />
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
  );
}
