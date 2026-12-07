import { Link } from "react-router-dom";
import type { WizardCompleteResponse } from "../../types/wizard";

export function CompletionStep({ result }: { result: WizardCompleteResponse }) {
  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
        <div className="h-1 bg-[#2d7a4f]" />
        <div className="p-8 text-center">
          <p className="mb-2 text-4xl">🎉</p>
          <h2 className="text-xl font-bold text-[#2d7a4f]">Setup Complete!</h2>
          <p className="mt-2 text-sm text-[#8c7e6e]">
            Your phone is ready to use.
          </p>
        </div>
      </div>

      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Phone Summary
          </h3>
          <div className="space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-[#8c7e6e]">Number</span>
              <span className="font-mono font-semibold text-[#2c2316]">
                {result.display_number}
              </span>
            </div>
            {result.friendly_name && (
              <div className="flex justify-between text-sm">
                <span className="text-[#8c7e6e]">Name</span>
                <span className="font-semibold text-[#2c2316]">
                  {result.friendly_name}
                </span>
              </div>
            )}
            <div className="flex justify-between text-sm">
              <span className="text-[#8c7e6e]">Server</span>
              <span className="font-mono text-[#2c2316]">
                {result.pop_server}
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-[#8c7e6e]">E911</span>
              <span
                className={`font-semibold ${result.e911_configured ? "text-[#2d7a4f]" : "text-[#b83d2e]"}`}
              >
                {result.e911_configured ? "Configured" : "Not configured"}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <Link
          to="/"
          className="block w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-center text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97]"
        >
          Go to Dashboard
        </Link>
        <Link
          to={`/phones/${result.did}`}
          className="block w-full text-center text-sm text-[#c27d0e] hover:underline"
        >
          Set up Parental Controls &rarr;
        </Link>
      </div>
    </div>
  );
}
