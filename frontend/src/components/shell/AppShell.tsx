import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { usePhoneHealth } from "../../hooks/usePhoneHealth";
import { needsAttention } from "../../utils/phoneHealth";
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

/**
 * Says from any screen that the phone needs attention, and leads to Home,
 * where the problem and its one action are. Home itself does not need it.
 */
function AttentionPill() {
  const { pathname } = useLocation();
  const { health } = usePhoneHealth();
  if (pathname === "/" || !needsAttention(health)) return null;
  const danger = health.tone === "danger";
  return (
    <Link className={danger ? "fa-attn fa-attn-danger" : "fa-attn"} to="/">
      <Icon name={danger ? "error" : "alert"} size={16} />
      Needs a look
    </Link>
  );
}

function HomeLink() {
  return (
    <Link to="/" className="fa-logolink">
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
export function AppShell({
  children,
  navigation = true,
}: {
  children: ReactNode;
  /** Off while there is nowhere to go but Home. */
  navigation?: boolean;
}) {
  const { pathname } = useLocation();

  if (pathname.startsWith("/setup")) {
    return (
      <div className="fa">
        <header className="fa-top">
          <HomeLink />
          <span className="fa-grow" />
          {/* Once setup is done there is nothing left to save. */}
          {pathname !== "/setup/done" && (
            <ButtonLink to="/" variant="quiet">
              Save and exit
            </ButtonLink>
          )}
        </header>
        {children}
      </div>
    );
  }

  return (
    <div className="fa">
      <header className="fa-top">
        <HomeLink />
        {navigation && (
          <nav className="fa-nav" aria-label="Primary">
            {DESTINATIONS.map(({ to, label, icon }) => (
              <NavLink key={to} to={to} end={to === "/"} className="fa-navlink">
                <Icon name={icon} />
                {label}
              </NavLink>
            ))}
          </nav>
        )}
        <PhoneSwitcher />
        <span className="fa-grow" />
        <AttentionPill />
        <AccountMenu />
      </header>
      {children}
      {navigation && <TabBar />}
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
