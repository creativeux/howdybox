import { useRef, useState } from "react";
import { ApiError } from "../api/client";
import {
  useParentalControls,
  useEnableControls,
  useDisableControls,
  useSetAfterHoursAction,
  useSetAllowAllCallers,
  useSetLockInternational,
  useVoicemails,
} from "../hooks/useParentalControls";
import {
  useAllowedContacts,
  useAddContact,
  useRemoveContact,
} from "../hooks/useAllowedContacts";
import { useSetSchedules, useRemoveSchedules } from "../hooks/usePhoneSchedule";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { formatPhoneNumber } from "../utils/phone";
import type {
  ContactResponse,
  ScheduleInput,
  ScheduleResponse,
} from "../types/parental-controls";

/* ------------------------------------------------------------------ */
/*  Design tokens                                                      */
/* ------------------------------------------------------------------ */

const PANEL =
  "pc-panel rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-[0_1px_3px_rgba(44,35,22,0.04),0_4px_16px_rgba(44,35,22,0.03)]";

/* ------------------------------------------------------------------ */
/*  Sub-components                                                     */
/* ------------------------------------------------------------------ */

function RockerToggle({
  checked,
  onChange,
  disabled = false,
}: {
  checked: boolean;
  onChange: (val: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => !disabled && onChange(!checked)}
      className="rocker-track"
      data-active={checked}
      data-disabled={disabled}
    >
      <span className="rocker-thumb" />
    </button>
  );
}

function SectionLabel({ label, sub }: { label: string; sub?: string }) {
  return (
    <div>
      <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
        {label}
      </h3>
      {sub && (
        <p className="mt-0.5 text-[12px] leading-relaxed text-[#b0a494]">
          {sub}
        </p>
      )}
    </div>
  );
}

function StatusIndicator({ active }: { active: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="relative flex items-center justify-center">
        <span
          className={`block h-3 w-3 rounded-full ${
            active ? "bg-[#2d7a4f]" : "bg-[#c4baa8]"
          }`}
          style={
            active
              ? { animation: "statusPulse 2.5s ease-in-out infinite" }
              : undefined
          }
        />
        {active && (
          <span className="absolute h-3 w-3 animate-ping rounded-full bg-[#2d7a4f] opacity-20" />
        )}
      </div>
      <span
        className={`text-sm font-semibold tracking-tight ${
          active ? "text-[#2d7a4f]" : "text-[#a09484]"
        }`}
      >
        {active ? "Protected" : "Inactive"}
      </span>
    </div>
  );
}

function ErrorNote({ message }: { message: string }) {
  return (
    <div className="mt-3 flex items-start gap-2 rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2.5">
      <span className="mt-0.5 text-xs text-[#b83d2e]">!</span>
      <p className="text-xs leading-relaxed text-[#b83d2e]">{message}</p>
    </div>
  );
}

/* ---- Allow All Callers ---- */

function AllowAllCallersToggle({
  did,
  allowAll,
}: {
  did: string;
  allowAll: boolean;
}) {
  const { setAllowAllCallers, isPending, error } = useSetAllowAllCallers(did);

  return (
    <div className={PANEL + " p-6"}>
      <div className="flex items-center justify-between">
        <SectionLabel
          label="Caller Bypass"
          sub="Allow all callers through (not just contacts)"
        />
        <RockerToggle
          checked={allowAll}
          onChange={(val) => setAllowAllCallers(val)}
          disabled={isPending}
        />
      </div>
      {allowAll && (
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-[#e0d4b8] bg-[#fdf8ee] px-3 py-2">
          <span className="text-xs text-[#9b6411]">
            All callers will ring through. Time schedules still apply.
          </span>
        </div>
      )}
      {error && <ErrorNote message={error.message} />}
    </div>
  );
}

/* ---- Lock International ---- */

function GlobeIcon({ locked }: { locked: boolean }) {
  return (
    <div
      className={`intl-globe flex h-10 w-10 items-center justify-center rounded-xl transition-colors duration-300 ${
        locked
          ? "bg-[#e8e0d4] text-[#a09484]"
          : "bg-[#c27d0e]/10 text-[#c27d0e]"
      }`}
    >
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={locked ? "" : "intl-globe-spin"}
      >
        <circle cx="12" cy="12" r="10" />
        <ellipse cx="12" cy="12" rx="4" ry="10" />
        <path d="M2 12h20" />
        {locked && (
          <line
            x1="4"
            y1="4"
            x2="20"
            y2="20"
            strokeWidth="2.5"
            className="text-[#b83d2e]"
            stroke="currentColor"
          />
        )}
      </svg>
    </div>
  );
}

function LockInternationalToggle({
  did,
  lockIntl,
}: {
  did: string;
  lockIntl: boolean;
}) {
  const { setLockInternational, isPending, error } =
    useSetLockInternational(did);

  return (
    <div className={PANEL + " p-6"}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3.5">
          <GlobeIcon locked={lockIntl} />
          <div>
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
              International Calls
            </h3>
            <p className="mt-0.5 text-[12px] leading-relaxed text-[#b0a494]">
              {lockIntl
                ? "Outbound international dialing blocked"
                : "International dialing permitted"}
            </p>
          </div>
        </div>
        <RockerToggle
          checked={lockIntl}
          onChange={(val) => setLockInternational(val)}
          disabled={isPending}
        />
      </div>

      {!lockIntl && (
        <div className="intl-warning mt-4 flex items-start gap-2.5 rounded-xl border border-[#e0d4b8] bg-gradient-to-r from-[#fdf8ee] to-[#fefcf5] px-4 py-3">
          <span className="mt-px text-sm leading-none">&#127758;</span>
          <div>
            <p className="text-[11px] font-semibold text-[#9b6411]">
              International dialing unlocked
            </p>
            <p className="mt-0.5 text-[11px] leading-relaxed text-[#b8a070]">
              Standard per-minute rates apply for calls outside the US &amp;
              Canada.
            </p>
          </div>
        </div>
      )}

      {lockIntl && (
        <div className="mt-4 flex items-center gap-2 rounded-xl border border-[#e0d8ca] bg-[#f5f2ec] px-4 py-2.5">
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="#a09484"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
          </svg>
          <p className="text-[11px] text-[#a09484]">
            Only domestic calls (US &amp; Canada) are permitted.
          </p>
        </div>
      )}

      {error && <ErrorNote message={error.message} />}
    </div>
  );
}

/* ---- Contacts ---- */

function ContactRow({
  contact,
  onRemove,
  isRemoving,
}: {
  contact: ContactResponse;
  onRemove: (id: string) => void;
  isRemoving: boolean;
}) {
  return (
    <div className="contact-card flex items-center justify-between rounded-xl border-[1.5px] border-[#e8e0d4] bg-white px-4 py-3">
      <div className="flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[#f0ece4] text-[11px] font-semibold text-[#8c7e6e]">
          {contact.display_name.charAt(0).toUpperCase()}
        </div>
        <div>
          <p className="text-sm font-medium text-[#2c2316]">
            {contact.display_name}
          </p>
          <p className="font-mono text-[11px] text-[#b0a494]">
            {formatPhoneNumber(contact.phone_number)}
          </p>
        </div>
      </div>
      <button
        type="button"
        onClick={() => onRemove(contact.id)}
        disabled={isRemoving}
        className="rounded-lg px-2.5 py-1 text-[11px] font-medium text-[#b83d2e] transition-colors hover:bg-[#fdf5f0] disabled:opacity-40"
      >
        Remove
      </button>
    </div>
  );
}

function AddContactForm({
  onSubmit,
  isPending,
  error,
}: {
  onSubmit: (phone: string, name: string, onSuccess: () => void) => void;
  isPending: boolean;
  error: Error | null;
}) {
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const phoneRef = useRef<HTMLInputElement>(null);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!phone.trim() || !name.trim()) return;
    onSubmit(phone.trim(), name.trim(), () => {
      setPhone("");
      setName("");
      phoneRef.current?.focus();
    });
  }

  const inputClass =
    "flex-1 rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-3 py-2 text-sm text-[#2c2316] placeholder:text-[#c4baa8] transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-[3px] focus:ring-[#c27d0e]/12";

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <div className="flex gap-2.5">
        <input
          ref={phoneRef}
          type="text"
          placeholder="Phone number"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          className={inputClass}
        />
        <input
          type="text"
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={100}
          className={inputClass}
        />
        <button
          type="submit"
          disabled={isPending || !phone.trim() || !name.trim()}
          className="rounded-lg bg-[#2c2316] px-4 py-2 text-sm font-medium text-[#f0ece4] shadow-sm transition-all hover:bg-[#3d3226] active:scale-[0.97] disabled:opacity-40"
        >
          {isPending ? "..." : "Add"}
        </button>
      </div>
      {error && <ErrorNote message={error.message} />}
    </form>
  );
}

function AllowedContactsList({ did }: { did: string }) {
  const { data, isLoading, isError } = useAllowedContacts(did);
  const {
    addContact,
    isPending: isAdding,
    error: addError,
  } = useAddContact(did);
  const {
    removeContact,
    isPending: isRemoving,
    error: removeError,
  } = useRemoveContact(did);

  return (
    <div className={PANEL + " p-6"}>
      <div className="mb-5 flex items-center justify-between">
        <SectionLabel label="Allowed Contacts" />
        {data && (
          <span className="rounded-full bg-[#f0ece4] px-2.5 py-0.5 font-mono text-[10px] font-medium text-[#8c7e6e]">
            {data.total}
          </span>
        )}
      </div>

      <AddContactForm
        onSubmit={(phone, name, onSuccess) =>
          addContact({ phone_number: phone, display_name: name }, { onSuccess })
        }
        isPending={isAdding}
        error={addError}
      />

      {isLoading && (
        <div className="mt-4 space-y-2">
          {[...Array(2)].map((_, i) => (
            <div
              key={i}
              className="h-14 animate-pulse rounded-xl bg-[#f0ece4]"
            />
          ))}
        </div>
      )}

      {isError && (
        <div className="mt-4">
          <ErrorNote message="Unable to load contacts" />
        </div>
      )}

      {data && data.contacts.length === 0 && (
        <div className="mt-5 rounded-xl border border-dashed border-[#d5cec2] px-4 py-6 text-center">
          <p className="text-xs text-[#b0a494]">
            No contacts yet. Add a phone number to allow incoming calls.
          </p>
        </div>
      )}

      {data && data.contacts.length > 0 && (
        <div className="mt-4 space-y-2">
          {data.contacts.map((contact) => (
            <ContactRow
              key={contact.id}
              contact={contact}
              onRemove={removeContact}
              isRemoving={isRemoving}
            />
          ))}
        </div>
      )}

      {removeError && <ErrorNote message={removeError.message} />}
    </div>
  );
}

/* ---- Schedule ---- */

const EMPTY_WEEKDAY: ScheduleInput = {
  schedule_type: "weekday",
  active_start: "08:00",
  active_end: "20:00",
};

const EMPTY_WEEKEND: ScheduleInput = {
  schedule_type: "weekend",
  active_start: "09:00",
  active_end: "21:00",
};

function ScheduleRow({
  schedule,
  onChange,
  onRemove,
}: {
  schedule: ScheduleInput;
  onChange: (updated: ScheduleInput) => void;
  onRemove: () => void;
}) {
  const label =
    schedule.schedule_type === "weekday" ? "Mon \u2013 Fri" : "Sat \u2013 Sun";
  const tag = schedule.schedule_type === "weekday" ? "WEEKDAY" : "WEEKEND";

  return (
    <div className="rounded-xl border-[1.5px] border-[#e0d8ca] bg-white p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <span className="rounded bg-[#f0ece4] px-2 py-0.5 text-[10px] font-semibold tracking-wider text-[#8c7e6e]">
            {tag}
          </span>
          <span className="text-sm font-medium text-[#2c2316]">{label}</span>
        </div>
        <button
          type="button"
          onClick={onRemove}
          className="text-[11px] text-[#b0a494] transition-colors hover:text-[#b83d2e]"
        >
          remove
        </button>
      </div>

      {/* Visual time bar */}
      <div className="mb-4 px-1">
        <div className="relative h-1.5 rounded-full bg-[#ece6da]">
          <div
            className="absolute top-0 h-full rounded-full bg-gradient-to-r from-[#c27d0e] to-[#d4940a]"
            style={{
              left: `${(parseInt(schedule.active_start.split(":")[0]) / 24) * 100}%`,
              right: `${100 - (parseInt(schedule.active_end.split(":")[0]) / 24) * 100}%`,
            }}
          />
        </div>
      </div>

      <div className="flex items-center gap-4">
        <label className="flex items-center gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#b0a494]">
            From
          </span>
          <input
            type="time"
            value={schedule.active_start}
            onChange={(e) =>
              onChange({ ...schedule, active_start: e.target.value })
            }
            className="time-input"
          />
        </label>
        <div className="h-px flex-1 bg-[#e0d8ca]" />
        <label className="flex items-center gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#b0a494]">
            Until
          </span>
          <input
            type="time"
            value={schedule.active_end}
            onChange={(e) =>
              onChange({ ...schedule, active_end: e.target.value })
            }
            className="time-input"
          />
        </label>
      </div>
    </div>
  );
}

function ScheduleEditor({
  did,
  currentSchedules,
}: {
  did: string;
  currentSchedules: ScheduleResponse[];
}) {
  const [weekday, setWeekday] = useState<ScheduleInput | null>(() => {
    const existing = currentSchedules.find(
      (s) => s.schedule_type === "weekday",
    );
    return existing ? { ...existing } : null;
  });
  const [weekend, setWeekend] = useState<ScheduleInput | null>(() => {
    const existing = currentSchedules.find(
      (s) => s.schedule_type === "weekend",
    );
    return existing ? { ...existing } : null;
  });

  const { setSchedules, isPending, error } = useSetSchedules(did);
  const {
    removeSchedules,
    isPending: isRemoving,
    error: removeError,
  } = useRemoveSchedules(did);

  function handleSave() {
    const schedules: ScheduleInput[] = [];
    if (weekday) schedules.push(weekday);
    if (weekend) schedules.push(weekend);
    if (schedules.length > 0) {
      setSchedules(schedules);
    }
  }

  function handleClear() {
    removeSchedules(undefined, {
      onSuccess: () => {
        setWeekday(null);
        setWeekend(null);
      },
    });
  }

  return (
    <div className={PANEL + " p-6"}>
      <div className="mb-5 flex items-center justify-between">
        <SectionLabel label="Active Hours" sub="When the phone accepts calls" />
      </div>

      <div className="mb-4 flex gap-2">
        {!weekday && (
          <button
            type="button"
            onClick={() => setWeekday(EMPTY_WEEKDAY)}
            className="rounded-lg border-[1.5px] border-dashed border-[#d5cec2] px-3.5 py-2 text-xs font-medium text-[#8c7e6e] transition-all hover:border-[#c27d0e] hover:text-[#9b6411]"
          >
            + Weekday
          </button>
        )}
        {!weekend && (
          <button
            type="button"
            onClick={() => setWeekend(EMPTY_WEEKEND)}
            className="rounded-lg border-[1.5px] border-dashed border-[#d5cec2] px-3.5 py-2 text-xs font-medium text-[#8c7e6e] transition-all hover:border-[#c27d0e] hover:text-[#9b6411]"
          >
            + Weekend
          </button>
        )}
      </div>

      <div className="space-y-3">
        {weekday && (
          <ScheduleRow
            schedule={weekday}
            onChange={setWeekday}
            onRemove={() => setWeekday(null)}
          />
        )}
        {weekend && (
          <ScheduleRow
            schedule={weekend}
            onChange={setWeekend}
            onRemove={() => setWeekend(null)}
          />
        )}
      </div>

      {(weekday || weekend) && (
        <div className="mt-5 flex gap-2.5">
          <button
            type="button"
            onClick={handleSave}
            disabled={isPending}
            className="rounded-lg bg-[#2c2316] px-4 py-2 text-sm font-medium text-[#f0ece4] shadow-sm transition-all hover:bg-[#3d3226] active:scale-[0.97] disabled:opacity-40"
          >
            {isPending ? "Saving..." : "Save Schedule"}
          </button>
          <button
            type="button"
            onClick={handleClear}
            disabled={isRemoving}
            className="rounded-lg border-[1.5px] border-[#e0d8ca] px-4 py-2 text-sm font-medium text-[#8c7e6e] transition-colors hover:bg-[#f0ece4] disabled:opacity-40"
          >
            {isRemoving ? "Clearing..." : "Clear All"}
          </button>
        </div>
      )}

      {error && <ErrorNote message={error.message} />}
      {removeError && <ErrorNote message={removeError.message} />}
    </div>
  );
}

/* ---- After Hours ---- */

function AfterHoursSelector({
  did,
  currentAction,
}: {
  did: string;
  currentAction: "voicemail" | "busy";
}) {
  const { setAfterHoursAction, isPending, error } = useSetAfterHoursAction(did);

  return (
    <div className={PANEL + " p-6"}>
      <div className="flex items-center justify-between">
        <SectionLabel
          label="After Hours"
          sub="Response for calls outside active hours"
        />
        <div className="flex overflow-hidden rounded-lg border-[1.5px] border-[#e0d8ca]">
          <button
            type="button"
            onClick={() => setAfterHoursAction("voicemail")}
            disabled={isPending}
            className={`px-3.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
              currentAction === "voicemail"
                ? "bg-[#2c2316] text-[#f0ece4]"
                : "bg-[#faf7f2] text-[#8c7e6e] hover:bg-[#f0ece4]"
            }`}
          >
            Voicemail
          </button>
          <button
            type="button"
            onClick={() => setAfterHoursAction("busy")}
            disabled={isPending}
            className={`border-l-[1.5px] border-[#e0d8ca] px-3.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
              currentAction === "busy"
                ? "bg-[#2c2316] text-[#f0ece4]"
                : "bg-[#faf7f2] text-[#8c7e6e] hover:bg-[#f0ece4]"
            }`}
          >
            Busy Signal
          </button>
        </div>
      </div>
      {error && <ErrorNote message={error.message} />}
    </div>
  );
}

/* ---- Enable Form (first-time setup) ---- */

function EnableForm({
  did,
  voicemailId,
  setVoicemailId,
  enable,
  isEnabling,
  enableError,
}: {
  did: string;
  voicemailId: string;
  setVoicemailId: (v: string) => void;
  enable: (req: { voicemail_id?: string }) => void;
  isEnabling: boolean;
  enableError: Error | null;
}) {
  const { data: voicemails, isLoading: voicemailsLoading } = useVoicemails();

  return (
    <div className={PANEL + " p-8"}>
      <div className="mb-6">
        <h2 className="text-lg font-semibold tracking-tight text-[#2c2316]">
          Set up Parental Controls
        </h2>
        <p className="mt-1 text-sm text-[#8c7e6e]">
          Configure call restrictions for {formatPhoneNumber(did)}
        </p>
      </div>

      <div className="space-y-4">
        <label className="block">
          <span className="mb-1.5 block text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Voicemail Box
          </span>
          {voicemailsLoading ? (
            <div className="h-10 animate-pulse rounded-lg bg-[#f0ece4]" />
          ) : (
            <select
              value={voicemailId}
              onChange={(e) => setVoicemailId(e.target.value)}
              className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-3 py-2.5 text-sm text-[#2c2316] transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-[3px] focus:ring-[#c27d0e]/12"
            >
              <option value="">Auto-detect</option>
              {voicemails?.map((v) => (
                <option key={v.mailbox} value={v.mailbox}>
                  {v.name} ({v.mailbox})
                </option>
              ))}
            </select>
          )}
        </label>

        <button
          type="button"
          onClick={() => enable({ voicemail_id: voicemailId || undefined })}
          disabled={isEnabling}
          className="rounded-lg bg-[#c27d0e] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
        >
          {isEnabling ? "Enabling..." : "Enable Controls"}
        </button>

        {enableError && <ErrorNote message={enableError.message} />}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Main page                                                          */
/* ------------------------------------------------------------------ */

export function ParentalControls() {
  const { selectedDid: did = "" } = useSelectedPhone();
  const {
    data: controls,
    isLoading,
    isError,
    error,
  } = useParentalControls(did);
  const {
    enable,
    isPending: isEnabling,
    error: enableError,
  } = useEnableControls(did);
  const {
    disable,
    isPending: isDisabling,
    error: disableError,
  } = useDisableControls(did);

  const [voicemailId, setVoicemailId] = useState("");

  if (!did) {
    return (
      <div className="min-h-screen bg-[#f5f2ec] p-8 font-sans">
        <p className="text-sm text-[#8c7e6e]">No phone number specified.</p>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f5f2ec] font-sans">
      {/* Subtle texture overlay */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-30" />

      <div className="relative mx-auto max-w-2xl px-8 py-10">
        {/* Header */}
        <div className="mb-10">
          <div className="flex items-start justify-between">
            <div>
              <h1 className="text-[22px] font-bold tracking-tight text-[#2c2316]">
                Parental Controls
              </h1>
              <p className="mt-1.5 font-mono text-[13px] tracking-wide text-[#b0a494]">
                {formatPhoneNumber(did)}
              </p>
            </div>
            {controls && <StatusIndicator active={controls.enabled} />}
          </div>

          {/* Divider with accent */}
          <div className="mt-6 flex items-center gap-3">
            <div className="h-[2px] w-8 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </div>

        {/* Loading */}
        {isLoading && (
          <div className="space-y-5">
            {[...Array(4)].map((_, i) => (
              <div
                key={i}
                className="h-24 animate-pulse rounded-2xl bg-[#ece6da]/60"
                style={{ animationDelay: `${i * 100}ms` }}
              />
            ))}
          </div>
        )}

        {/* Error — not configured (404) → show enable form */}
        {isError && error instanceof ApiError && error.status === 404 && (
          <EnableForm
            did={did}
            voicemailId={voicemailId}
            setVoicemailId={setVoicemailId}
            enable={enable}
            isEnabling={isEnabling}
            enableError={enableError}
          />
        )}

        {/* Error — other */}
        {isError && !(error instanceof ApiError && error.status === 404) && (
          <div className="pc-panel rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] p-6">
            <p className="text-sm font-medium text-[#b83d2e]">
              Unable to load parental controls
            </p>
            <p className="mt-1 text-xs text-[#c4756a]">{error?.message}</p>
          </div>
        )}

        {/* Controls loaded */}
        {controls && (
          <div className="space-y-5">
            {/* Master switch */}
            <div className={PANEL + " p-6"}>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div
                    className={`flex h-10 w-10 items-center justify-center rounded-xl ${
                      controls.enabled
                        ? "bg-[#2d7a4f]/10 text-[#2d7a4f]"
                        : "bg-[#e8e0d4] text-[#a09484]"
                    }`}
                  >
                    <svg
                      width="18"
                      height="18"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      {controls.enabled ? (
                        <>
                          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                          <path d="m9 12 2 2 4-4" />
                        </>
                      ) : (
                        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                      )}
                    </svg>
                  </div>
                  <SectionLabel label="Master Control" />
                </div>

                {controls.enabled ? (
                  <button
                    type="button"
                    onClick={() => disable()}
                    disabled={isDisabling}
                    className="rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-4 py-2 text-xs font-medium text-[#8c7e6e] transition-all hover:border-[#b83d2e]/30 hover:text-[#b83d2e] active:scale-[0.97] disabled:opacity-40"
                  >
                    {isDisabling ? "Disabling..." : "Disable"}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => enable({})}
                    disabled={isEnabling}
                    className="rounded-lg bg-[#c27d0e] px-4 py-2 text-xs font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-40"
                  >
                    {isEnabling ? "Enabling..." : "Re-enable"}
                  </button>
                )}
              </div>
              {disableError && <ErrorNote message={disableError.message} />}
            </div>

            {/* Allow All Callers */}
            <AllowAllCallersToggle
              did={did}
              allowAll={controls.allow_all_callers}
            />

            {/* International Calling */}
            <LockInternationalToggle
              did={did}
              lockIntl={controls.lock_international}
            />

            {/* Contacts */}
            <AllowedContactsList did={did} />

            {/* Schedule */}
            <ScheduleEditor did={did} currentSchedules={controls.schedules} />

            {/* After Hours */}
            <AfterHoursSelector
              did={did}
              currentAction={controls.after_hours_action}
            />
          </div>
        )}
      </div>
    </div>
  );
}
