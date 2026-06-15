import { useState } from "react";
import {
  BrowserRouter,
  NavLink,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import {
  DashboardIcon,
  GearIcon,
  LogoutIcon,
  PhoneIcon,
  SearchIcon,
  ShieldIcon,
  UsersIcon,
} from "./components/NavIcons";
import { PhoneSwitcher } from "./components/PhoneSwitcher";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { UserMenu } from "./components/UserMenu";
import { useAuth } from "./hooks/useAuth";
import { AuthProvider } from "./contexts/AuthContext";
import { PhoneProvider } from "./contexts/PhoneContext";
import { AuthCallbackPage } from "./pages/AuthCallbackPage";
import { CallLog } from "./pages/CallLog";
import { Dashboard } from "./pages/Dashboard";
import { Diagnostic } from "./pages/Diagnostic";
import { LoginPage } from "./pages/LoginPage";
import { ParentalControls } from "./pages/ParentalControls";
import { RegisterPage } from "./pages/RegisterPage";
import { Family } from "./pages/Family";
import { SetupWizard } from "./pages/SetupWizard";

function NavBar() {
  const location = useLocation();
  const isWizard = location.pathname.startsWith("/setup");
  // Track which path the menu was opened on; menu auto-closes on navigation
  const [menuOpenPath, setMenuOpenPath] = useState<string | null>(null);
  const mobileOpen = menuOpenPath === location.pathname;
  const { logout } = useAuth();

  const toggleMobile = () =>
    setMenuOpenPath((prev) => (prev ? null : location.pathname));

  const navLinkClass = ({ isActive }: { isActive: boolean }, mobile = false) =>
    `flex items-center gap-${mobile ? "2.5" : "2"} px-3 py-${mobile ? "2" : "1.5"} rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-[#2c2316] text-[#f0ece4] shadow-sm"
        : "text-[#8c7e6e] hover:text-[#2c2316] hover:bg-[#f0ece4]"
    }`;

  const desktopLink = (props: { isActive: boolean }) => navLinkClass(props);
  const mobileLink = (props: { isActive: boolean }) =>
    navLinkClass(props, true);

  return (
    <nav className="sticky top-0 z-20 border-b border-[#e0d8ca]/80 bg-[#fdfcf9]/90 px-4 py-3 font-sans backdrop-blur-sm sm:px-8">
      <div className="flex items-center gap-3 sm:gap-5">
        <div className="mr-1 flex items-center gap-2 sm:mr-2">
          <img src="/howdybox.png" alt="HowdyBox" className="h-7 w-7" />
          <span className="text-lg font-bold tracking-tight text-[#2c2316]">
            HowdyBox
          </span>
        </div>
        <div className="hidden h-4 w-px bg-[#e0d8ca] sm:block" />
        <div className="hidden items-center gap-1 sm:flex">
          <NavLink to="/" className={desktopLink} end>
            <DashboardIcon />
            Dashboard
          </NavLink>
          <NavLink to="/calls" className={desktopLink}>
            <PhoneIcon />
            Call Log
          </NavLink>
          <NavLink to="/controls" className={desktopLink}>
            <ShieldIcon />
            Controls
          </NavLink>
        </div>
        <div className="ml-auto flex items-center gap-3">
          {!isWizard && (
            <div className="hidden sm:block">
              <PhoneSwitcher />
            </div>
          )}
          <div className="hidden sm:block">
            <UserMenu />
          </div>
          <button
            onClick={toggleMobile}
            className="rounded-lg p-1.5 text-[#8c7e6e] transition-colors hover:bg-[#f0ece4] hover:text-[#2c2316] sm:hidden"
            aria-label="Toggle menu"
            aria-expanded={mobileOpen}
          >
            <svg
              className="h-5 w-5"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              {mobileOpen ? (
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M6 18L18 6M6 6l12 12"
                />
              ) : (
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5"
                />
              )}
            </svg>
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div className="mt-3 flex flex-col gap-1 border-t border-[#e0d8ca]/60 pt-3 sm:hidden">
          {!isWizard && (
            <div className="mb-2 px-1">
              <PhoneSwitcher />
            </div>
          )}

          <NavLink to="/" className={mobileLink} end>
            <DashboardIcon />
            Dashboard
          </NavLink>
          <NavLink to="/calls" className={mobileLink}>
            <PhoneIcon />
            Call Log
          </NavLink>
          <NavLink to="/controls" className={mobileLink}>
            <ShieldIcon />
            Controls
          </NavLink>

          <div className="mt-2 border-t border-[#e0d8ca]/60 pt-2">
            <NavLink to="/diagnostic" className={mobileLink}>
              <SearchIcon />
              Diagnostic
            </NavLink>
            <NavLink to="/family" className={mobileLink}>
              <UsersIcon />
              Family
            </NavLink>
            <NavLink to="/setup" className={mobileLink}>
              <GearIcon />
              Setup
            </NavLink>
          </div>

          <div className="mt-2 border-t border-[#e0d8ca]/60 pt-2">
            <button
              onClick={() => {
                setMenuOpenPath(null);
                logout();
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm font-medium text-[#8c7e6e] transition-colors hover:text-[#b83d2e]"
            >
              <LogoutIcon />
              Sign out
            </button>
          </div>
        </div>
      )}
    </nav>
  );
}

function AuthenticatedApp() {
  return (
    <PhoneProvider>
      <div className="flex min-h-screen flex-col">
        <NavBar />
        <div className="flex-1 bg-[#f5f2ec]">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/calls" element={<CallLog />} />
            <Route path="/diagnostic" element={<Diagnostic />} />
            <Route path="/controls" element={<ParentalControls />} />
            <Route path="/family" element={<Family />} />
            <Route path="/setup" element={<SetupWizard />} />
          </Routes>
        </div>
      </div>
    </PhoneProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/auth/callback" element={<AuthCallbackPage />} />
          <Route
            path="/*"
            element={
              <ProtectedRoute>
                <AuthenticatedApp />
              </ProtectedRoute>
            }
          />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
