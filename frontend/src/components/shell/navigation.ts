import type { IconName } from "../ui/icons";

export interface Destination {
  to: string;
  label: string;
  icon: IconName;
}

/** The app's primary destinations. Everything else lives under Settings. */
export const DESTINATIONS: readonly Destination[] = [
  { to: "/", label: "Home", icon: "dial" },
  { to: "/calls", label: "Calls", icon: "phone" },
  { to: "/controls", label: "Controls", icon: "schedule" },
];
