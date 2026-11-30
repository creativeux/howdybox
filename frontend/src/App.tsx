import { BrowserRouter, Route, Routes } from "react-router-dom";
import { NavBar } from "./components/NavBar";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthProvider } from "./contexts/AuthContext";
import { EditionProvider } from "./contexts/EditionContext";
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
    <EditionProvider>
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
    </EditionProvider>
  );
}
