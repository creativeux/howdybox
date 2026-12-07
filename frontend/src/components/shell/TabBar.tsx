import { NavLink } from "react-router-dom";
import { Icon } from "../ui/Icon";
import { DESTINATIONS } from "./navigation";

/** Bottom navigation on a phone; hidden at desktop widths. */
export function TabBar() {
  return (
    <nav className="fa-tabbar" aria-label="Primary">
      {DESTINATIONS.map(({ to, label, icon }) => (
        <NavLink key={to} to={to} end={to === "/"} className="fa-tab">
          <Icon name={icon} size={24} />
          {label}
        </NavLink>
      ))}
    </nav>
  );
}
