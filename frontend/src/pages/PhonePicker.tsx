import { Link } from "react-router-dom";
import { useDIDs } from "../hooks/useParentalControls";
import { formatPhoneNumber } from "../utils/phone";

export function PhonePicker() {
  const { data: dids, isLoading, isError } = useDIDs();

  return (
    <div className="relative mx-auto max-w-2xl px-8 py-12 font-sans">
      {/* Dot-grid texture */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative">
        <div className="mb-8">
          <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
            Phones
          </h1>
          <p className="mt-1 text-sm text-[#8c7e6e]">
            Select a phone number to manage its parental controls.
          </p>
          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </div>

        {isLoading && (
          <div className="space-y-3">
            {[...Array(3)].map((_, i) => (
              <div
                key={i}
                className="h-16 animate-pulse rounded-2xl bg-[#ece6da]/60"
              />
            ))}
          </div>
        )}

        {isError && (
          <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] p-6">
            <p className="text-sm font-medium text-[#b83d2e]">
              Unable to load phone numbers
            </p>
          </div>
        )}

        {dids && dids.length === 0 && (
          <p className="py-8 text-center text-sm text-[#b0a494]">
            No phone numbers found in your VoIP.ms account.
          </p>
        )}

        {dids && dids.length > 0 && (
          <div className="space-y-3">
            {dids.map((did) => (
              <Link
                key={did.did}
                to={`/phones/${did.did}`}
                className="contact-card hb-card flex items-center gap-4 rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] px-5 py-4 shadow-sm"
              >
                {/* Rotary phone dial icon */}
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#c27d0e]/10">
                  <svg
                    className="h-5 w-5 text-[#c27d0e]"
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

                <div className="flex-1">
                  <p className="font-mono text-sm font-medium text-[#2c2316]">
                    {formatPhoneNumber(did.did)}
                  </p>
                  {did.description && (
                    <p className="mt-0.5 text-xs text-[#8c7e6e]">
                      {did.description}
                    </p>
                  )}
                </div>
                <span className="text-[#b0a494]">&rarr;</span>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
