/** Path data for the design system's icon set (24px grid, 1.75 stroke). */
const PHONE =
  "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z";

export const ICON_PATHS = {
  dial: {
    circles: [
      [12, 12, 9],
      [12, 12, 1.6],
    ],
    paths: [
      "M15.95 8.32h.01M12.09 6.60h.01M8.18 8.18h.01M6.60 12.09h.01M8.32 15.95h.01M12.28 17.39h.01M17.75 14.32L20.34 15.37",
    ],
  },
  phone: { circles: [], paths: [PHONE] },
  "call-incoming": { circles: [], paths: [PHONE, "M21 3l-6 6M15 4v5h5"] },
  "call-outgoing": { circles: [], paths: [PHONE, "M15 9l6-6M16 3h5v5"] },
  "call-missed": { circles: [], paths: [PHONE, "M16 3l5 5M21 3l-5 5"] },
  voicemail: {
    circles: [
      [6.5, 12, 3.5],
      [17.5, 12, 3.5],
    ],
    paths: ["M6.5 15.5h11"],
  },
  blocked: { circles: [[12, 12, 9]], paths: ["M5.6 5.6l12.8 12.8"] },
  schedule: { circles: [[12, 12, 9]], paths: ["M12 7v5l3 2"] },
  contact: { circles: [[12, 8, 4]], paths: ["M4 21a8 8 0 0 1 16 0"] },
  emergency: {
    circles: [],
    paths: ["M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9"],
  },
  "line-health": { circles: [], paths: ["M3 12h4l2-6 4 12 2-6h6"] },
  bell: {
    circles: [],
    paths: ["M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z", "M10 21h4"],
  },
  globe: {
    circles: [[12, 12, 9]],
    paths: ["M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"],
  },
  check: { circles: [[12, 12, 9]], paths: ["M8 12.5l3 3 5-6"] },
  alert: { circles: [], paths: ["M12 3l10 18H2z", "M12 10v5M12 18v.5"] },
  error: { circles: [[12, 12, 9]], paths: ["M9 9l6 6M15 9l-6 6"] },
  info: { circles: [[12, 12, 9]], paths: ["M12 11v6M12 7.5v.5"] },
  pending: {
    circles: [
      [12, 12, 9],
      [12, 12, 1.5],
    ],
    paths: [],
  },
  progress: { circles: [], paths: ["M12 3a9 9 0 1 0 9 9", "M12 7v5l3 2"] },
  hold: { circles: [[12, 12, 9]], paths: ["M10 9v6M14 9v6"] },
  "cloud-off": {
    circles: [],
    paths: [
      "M7 18a4 4 0 0 1-.5-8 6 6 0 0 1 11.5 1.5A3.5 3.5 0 0 1 17.5 18z",
      "M4 4l16 16",
    ],
  },
  ended: { circles: [[12, 12, 9]], paths: ["M8 12h8"] },
  "chevron-right": { circles: [], paths: ["M9 6l6 6-6 6"] },
  "chevron-down": { circles: [], paths: ["M6 9l6 6 6-6"] },
} as const satisfies Record<
  string,
  {
    circles: readonly (readonly [number, number, number])[];
    paths: readonly string[];
  }
>;

export type IconName = keyof typeof ICON_PATHS;
