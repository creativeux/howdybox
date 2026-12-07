import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { Avatar } from "../ui/Avatar";
import { ButtonLink } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Logo } from "../ui/Logo";
import { Menu } from "../ui/Menu";
import { DESTINATIONS } from "./navigation";
import { PhoneSwitcher } from "./PhoneSwitcher";
import { TabBar } from "./TabBar";

function AccountMenu() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <Menu
      label="Account"
      triggerClassName="fa-avatarbtn"
      triggerLabel={`Account menu for ${user.name}`}
      trigger={<Avatar name={user.name} imageUrl={user.avatar_url} />}
    >
      {(close) => (
        <>
          <div className="fa-menu-head">
            <b style={{ display: "block" }}>{user.name}</b>
            <span className="fa-small">{user.email}</span>
          </div>
          <Link to="/settings" role="menuitem" onClick={close}>
            Settings
          </Link>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              close();
              logout();
            }}
          >
            Sign out
          </button>
        </>
      )}
    </Menu>
  );
}

function HomeLink() {
  return (
    <Link to="/" style={{ display: "inline-flex" }}>
      <Logo variant="mark" className="fa-logo-mark" />
      <Logo className="fa-logo-wide" />
    </Link>
  );
}

/**
 * Frame of the signed-in app: a header (logo, primary navigation at desktop
 * widths, phone switcher, account menu) and bottom navigation on a phone.
 * Setup gets a quieter frame: only the logo and a way out.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();

  if (pathname.startsWith("/setup")) {
    return (
      <div className="fa">
        <header className="fa-top">
          <HomeLink />
          <span className="fa-grow" />
          <ButtonLink to="/" variant="quiet">
            Save and exit
          </ButtonLink>
        </header>
        {children}
      </div>
    );
  }

  return (
    <div className="fa">
      <header className="fa-top">
        <HomeLink />
        <nav className="fa-nav" aria-label="Primary">
          {DESTINATIONS.map(({ to, label, icon }) => (
            <NavLink key={to} to={to} end={to === "/"} className="fa-navlink">
              <Icon name={icon} />
              {label}
            </NavLink>
          ))}
        </nav>
        <PhoneSwitcher />
        <span className="fa-grow" />
        <AccountMenu />
      </header>
      {children}
      <TabBar />
    </div>
  );
}

/** The content area of a screen built on the design system. */
export function Page({
  children,
  narrow = false,
}: {
  children: ReactNode;
  /** A single reading column, for settings and forms. */
  narrow?: boolean;
}) {
  return (
    <main className={narrow ? "fa-main fa-main-narrow" : "fa-main"}>
      {children}
    </main>
  );
}
