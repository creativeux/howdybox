import { Link } from "react-router-dom";

interface SetupRequiredProps {
  heading?: string;
  description?: string;
}

export function SetupRequired({
  heading = "Connect your VoIP.ms account",
  description = "To get started, connect your VoIP.ms credentials in the setup wizard. This lets HowdyBox manage your phone.",
}: SetupRequiredProps) {
  return (
    <div className="rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] p-8 text-center shadow-sm">
      <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-[#f0ece4]">
        <svg
          className="h-6 w-6 text-[#8c7e6e]"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.5}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M2.25 6.75c0 8.284 6.716 15 15 15h2.25a2.25 2.25 0 002.25-2.25v-1.372c0-.516-.351-.966-.852-1.091l-4.423-1.106c-.44-.11-.902.055-1.173.417l-.97 1.293c-.282.376-.769.542-1.21.38a12.035 12.035 0 01-7.143-7.143c-.162-.441.004-.928.38-1.21l1.293-.97c.363-.271.527-.734.417-1.173L6.963 3.102a1.125 1.125 0 00-1.091-.852H4.5A2.25 2.25 0 002.25 4.5v2.25z"
          />
        </svg>
      </div>
      <h2 className="mb-2 text-lg font-bold text-[#2c2316]">{heading}</h2>
      <p className="mb-6 text-sm text-[#8c7e6e]">{description}</p>
      <Link
        to="/setup"
        className="inline-flex items-center gap-2 rounded-lg bg-gray-900 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-gray-800"
      >
        Go to Setup
        <svg
          className="h-4 w-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M13.5 4.5L21 12m0 0l-7.5 7.5M21 12H3"
          />
        </svg>
      </Link>
    </div>
  );
}
