import { useState } from "react";
import { useWizardSubAccount } from "../../hooks/useWizardSubAccount";

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          // Clipboard API unavailable (e.g., HTTP context)
        }
      }}
      className="rounded border border-[#e0d8ca] px-2 py-0.5 text-[11px] font-medium text-[#8c7e6e] hover:bg-[#f0ece4]"
    >
      {copied ? "Copied!" : "Copy"}
    </button>
  );
}

export function SubAccountStep() {
  const {
    servers,
    defaultServer,
    isLoadingServers,
    createSubAccount,
    isCreating,
    subAccountResult,
    createError,
    resetCreate,
  } = useWizardSubAccount();

  const [username, setUsername] = useState("");
  const [popServer, setPopServer] = useState("");

  const selectedServer = popServer || defaultServer;

  async function handleCreate() {
    resetCreate();
    try {
      await createSubAccount({
        username: username || undefined,
        popServer: selectedServer || undefined,
      });
    } catch {
      // Error state is tracked by TanStack Query via createError
    }
  }

  if (subAccountResult) {
    return (
      <div className="space-y-6">
        <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
          <div className="h-1 bg-[#2d7a4f]" />
          <div className="p-6">
            <div className="mb-4 flex items-center gap-2">
              <svg
                className="h-5 w-5 text-[#2d7a4f]"
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path
                  fillRule="evenodd"
                  d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                  clipRule="evenodd"
                />
              </svg>
              <h3 className="text-sm font-bold text-[#2d7a4f]">
                Phone Account Created
              </h3>
            </div>

            <div className="space-y-3">
              {[
                ["SIP Username", subAccountResult.sip_username],
                ["SIP Password", subAccountResult.sip_password],
                ["POP Server", subAccountResult.pop_server],
              ].map(([label, value]) => (
                <div
                  key={label}
                  className="flex items-center justify-between rounded-lg bg-white/60 px-3 py-2"
                >
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#8c7e6e]">
                      {label}
                    </p>
                    <p className="font-mono text-sm font-semibold text-[#2c2316]">
                      {value}
                    </p>
                  </div>
                  <CopyButton text={value} />
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="rounded-2xl border-[1.5px] border-[#d4c5a0] bg-[#faf6eb] px-5 py-4">
          <p className="text-sm font-medium text-[#8c6d1f]">
            Save this password — you&apos;ll need it in the next step to
            configure your ATA device.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="space-y-4 p-6">
          <div>
            <label
              htmlFor="sub-username"
              className="mb-1 block text-sm font-medium text-[#2c2316]"
            >
              Phone Name (optional)
            </label>
            <input
              id="sub-username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g., kids-phone"
              className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none focus:border-[#c27d0e]"
            />
            <p className="mt-1 text-xs text-[#8c7e6e]">
              Used as the SIP username. Leave blank to auto-generate.
            </p>
          </div>

          <div>
            <label
              htmlFor="pop-server"
              className="mb-1 block text-sm font-medium text-[#2c2316]"
            >
              POP Server
            </label>
            <select
              id="pop-server"
              value={selectedServer}
              onChange={(e) => setPopServer(e.target.value)}
              disabled={isLoadingServers}
              className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] outline-none focus:border-[#c27d0e]"
            >
              {servers.map((s) => (
                <option key={s.hostname} value={s.hostname}>
                  {s.name} ({s.hostname}){s.recommended ? " — Recommended" : ""}
                </option>
              ))}
            </select>
          </div>

          {createError && (
            <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2">
              <p className="text-sm text-[#b83d2e]">{createError.message}</p>
            </div>
          )}

          <button
            type="button"
            onClick={handleCreate}
            disabled={isCreating}
            className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
          >
            {isCreating ? "Creating..." : "Create Phone Account"}
          </button>
        </div>
      </div>
    </div>
  );
}
