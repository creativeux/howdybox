import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { CallLog } from "./pages/CallLog";
import { Dashboard } from "./pages/Dashboard";

function NavBar() {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-gray-800 text-white shadow-sm"
        : "text-gray-500 hover:text-gray-900 hover:bg-gray-100"
    }`;

  return (
    <nav
      className="border-b border-gray-200/80 bg-white/80 px-8 py-3 backdrop-blur-sm"
      style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
    >
      <div className="flex items-center gap-5">
        <span className="mr-2 text-lg font-bold tracking-tight text-gray-900">
          HowdyBox
        </span>
        <div className="h-4 w-px bg-gray-200" />
        <NavLink to="/" className={linkClass} end>
          Dashboard
        </NavLink>
        <NavLink to="/calls" className={linkClass}>
          Call Log
        </NavLink>
      </div>
    </nav>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <NavBar />
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/calls" element={<CallLog />} />
      </Routes>
    </BrowserRouter>
  );
}
