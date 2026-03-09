import {
  BrowserRouter,
  NavLink,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { PhoneSwitcher } from "./components/PhoneSwitcher";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { UserMenu } from "./components/UserMenu";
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

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-[#2c2316] text-[#f0ece4] shadow-sm"
        : "text-[#8c7e6e] hover:text-[#2c2316] hover:bg-[#f0ece4]"
    }`;

  return (
    <nav className="relative z-10 border-b border-[#e0d8ca]/80 bg-[#fdfcf9]/90 px-8 py-3 font-sans backdrop-blur-sm">
      <div className="flex items-center gap-5">
        <div className="mr-2 flex items-center gap-2">
          <img src="/howdybox.png" alt="HowdyBox" className="h-7 w-7" />
          <span className="text-lg font-bold tracking-tight text-[#2c2316]">
            HowdyBox
          </span>
        </div>
        <div className="h-4 w-px bg-[#e0d8ca]" />
        <NavLink to="/" className={linkClass} end>
          Dashboard
        </NavLink>
        <NavLink to="/calls" className={linkClass}>
          Call Log
        </NavLink>
        <NavLink to="/controls" className={linkClass}>
          Controls
        </NavLink>
        <div className="ml-auto flex items-center gap-3">
          {!isWizard && <PhoneSwitcher />}
          <UserMenu />
        </div>
      </div>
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
