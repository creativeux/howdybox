import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { PhoneProvider } from "./contexts/PhoneContext";
import { CallLog } from "./pages/CallLog";
import { Dashboard } from "./pages/Dashboard";
import { Diagnostic } from "./pages/Diagnostic";
import { ParentalControls } from "./pages/ParentalControls";
import { PhonePicker } from "./pages/PhonePicker";
import { SetupWizard } from "./pages/SetupWizard";

function NavBar() {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-gray-800 text-white shadow-sm"
        : "text-gray-500 hover:text-gray-900 hover:bg-gray-100"
    }`;

  return (
    <nav className="border-b border-gray-200/80 bg-white/80 px-8 py-3 backdrop-blur-sm font-sans">
      <div className="flex items-center gap-5">
        <div className="mr-2 flex items-center gap-2">
          <img src="/howdybox.png" alt="HowdyBox" className="h-7 w-7" />
          <span className="text-lg font-bold tracking-tight text-gray-900">
            HowdyBox
          </span>
        </div>
        <div className="h-4 w-px bg-gray-200" />
        <NavLink to="/" className={linkClass} end>
          Dashboard
        </NavLink>
        <NavLink to="/calls" className={linkClass}>
          Call Log
        </NavLink>
        <NavLink to="/diagnostic" className={linkClass}>
          Diagnostic
        </NavLink>
        <NavLink to="/phones" className={linkClass}>
          Controls
        </NavLink>
        <NavLink to="/setup" className={linkClass}>
          Setup
        </NavLink>
      </div>
    </nav>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <PhoneProvider>
        <div className="flex min-h-screen flex-col">
          <NavBar />
          <div className="flex-1 bg-[#f5f2ec]">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/calls" element={<CallLog />} />
              <Route path="/diagnostic" element={<Diagnostic />} />
              <Route path="/phones" element={<PhonePicker />} />
              <Route path="/phones/:did" element={<ParentalControls />} />
              <Route path="/setup" element={<SetupWizard />} />
            </Routes>
          </div>
        </div>
      </PhoneProvider>
    </BrowserRouter>
  );
}
