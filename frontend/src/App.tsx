import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { CallLog } from "./pages/CallLog";
import { Dashboard } from "./pages/Dashboard";

function NavBar() {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded text-sm font-medium ${
      isActive ? "bg-gray-900 text-white" : "text-gray-600 hover:text-gray-900"
    }`;

  return (
    <nav className="border-b border-gray-200 bg-white px-8 py-3">
      <div className="flex items-center gap-4">
        <span className="mr-4 text-lg font-bold text-gray-900">HowdyBox</span>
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
