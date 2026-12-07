import type { ReactNode } from "react";
import { Logo } from "../components/ui";

/**
 * The frame of the screens shown before sign-in: the wordmark over a single
 * centred column. These screens render outside the app shell.
 */
export function SignedOutLayout({ children }: { children: ReactNode }) {
  return (
    <div className="fa">
      <main
        className="fa-main"
        style={{
          width: "100%",
          maxWidth: 448,
          margin: "0 auto",
          justifyContent: "center",
          padding: "48px 24px",
        }}
      >
        <Logo />
        {children}
      </main>
    </div>
  );
}
