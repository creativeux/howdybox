import { useCallback, useEffect, useRef, useState } from "react";
import { SetupRequired } from "../components/SetupRequired";
import { useAuth } from "../hooks/useAuth";
import {
  useParentalControls,
  useEnableControls,
  useDisableControls,
  useSetAfterHoursAction,
  useSetAllowAllCallers,
  useSetLockInternational,
  useSetTimezone,
  useVoicemails,
} from "../hooks/useParentalControls";
import {
  useAllowedContacts,
  useAddContact,
  useRemoveContact,
  useSetContactEmergency,
  useSupportedTimezones,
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

function ErrorNote({ message }: { message: string }) {
  return (
    <div className="mt-3 flex items-start gap-2 rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2.5">
      <span className="mt-0.5 text-xs text-[#b83d2e]">!</span>
      <p className="text-xs leading-relaxed text-[#b83d2e]">{message}</p>
    </div>
  );
}

/* ---- International Calls ---- */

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

function InternationalCallsCard({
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

/* ---- Contacts + Caller Bypass ---- */

function ContactRow({
  contact,
  onRemove,
  isRemoving,
  onSetEmergency,
  isSettingEmergency,
}: {
  contact: ContactResponse;
  onRemove: (id: string) => void;
  isRemoving: boolean;
  onSetEmergency: (contactId: string, emergency: boolean) => void;
  isSettingEmergency: boolean;
}) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    function handleClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function handleEscape(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open]);

  return (
    <div
      className={`contact-card flex items-center justify-between gap-2 rounded-xl border-[1.5px] border-[#e8e0d4] bg-white px-4 py-3${
        // Lift the card (and its dropdown) above sibling cards while the menu is
        // open — sibling :hover applies a transform, which creates a stacking
        // context that would otherwise paint over the menu.
        open ? " relative z-20" : ""
      }`}
    >
      <div className="min-w-0">
        <p className="flex items-center gap-2 text-sm font-medium text-[#2c2316]">
          <span className="truncate">{contact.display_name}</span>
          {contact.emergency && (
            <span className="shrink-0 rounded-full bg-[#fde9e4] px-2 py-0.5 text-[10px] font-semibold text-[#b83d2e]">
              Emergency
            </span>
          )}
        </p>
        <p className="font-mono text-[11px] text-[#b0a494]">
          {formatPhoneNumber(contact.phone_number)}
        </p>
      </div>

      <div ref={menuRef} className="relative shrink-0">
        <button
          type="button"
          onClick={() => setOpen((prev) => !prev)}
          aria-haspopup="true"
          aria-expanded={open}
          aria-label={`Actions for ${contact.display_name}`}
          className="flex h-8 w-8 items-center justify-center rounded-lg text-[#8c7e6e] transition-colors hover:bg-[#f0ece4] hover:text-[#2c2316] focus:outline-none focus:ring-2 focus:ring-[#c27d0e]/40"
        >
          <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor">
            <circle cx="12" cy="5" r="1.6" />
            <circle cx="12" cy="12" r="1.6" />
            <circle cx="12" cy="19" r="1.6" />
          </svg>
        </button>

        {open && (
          <div
            role="menu"
            className="absolute right-0 top-full z-50 mt-2 w-52 overflow-hidden rounded-xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-[0_8px_24px_rgba(44,35,22,0.1),0_2px_6px_rgba(44,35,22,0.06)]"
          >
            <button
              type="button"
              role="menuitemcheckbox"
              aria-checked={contact.emergency}
              onClick={() => onSetEmergency(contact.id, !contact.emergency)}
              disabled={isSettingEmergency}
              title="Emergency contacts ring any hour, bypassing the schedule."
              className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left text-sm text-[#2c2316] transition-colors hover:bg-[#faf7f2] disabled:opacity-40"
            >
              <span className="whitespace-nowrap">Emergency contact</span>
              <span
                aria-hidden="true"
                className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border transition-colors ${
                  contact.emergency
                    ? "border-[#c27d0e] bg-[#c27d0e] text-white"
                    : "border-[#d8cfc0] bg-white text-transparent"
                }`}
              >
                <svg
                  className="h-3 w-3"
                  viewBox="0 0 20 20"
                  fill="currentColor"
                >
                  <path
                    fillRule="evenodd"
                    d="M16.704 5.29a1 1 0 010 1.42l-7.5 7.5a1 1 0 01-1.414 0l-3.5-3.5a1 1 0 111.414-1.42l2.793 2.794 6.793-6.794a1 1 0 011.414 0z"
                    clipRule="evenodd"
                  />
                </svg>
              </span>
            </button>
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onRemove(contact.id);
              }}
              disabled={isRemoving}
              className="flex w-full items-center gap-2.5 border-t border-[#e0d8ca] px-3.5 py-2.5 text-left text-sm text-[#b83d2e] transition-colors hover:bg-[#fdf5f0] disabled:opacity-40"
            >
              <svg
                className="h-4 w-4 shrink-0 opacity-70"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={1.8}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0"
                />
              </svg>
              Remove
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function AddContactForm({
  onSubmit,
  isPending,
  error,
}: {
  onSubmit: (
    phone: string,
    name: string,
    emergency: boolean,
    onSuccess: () => void,
  ) => void;
  isPending: boolean;
  error: Error | null;
}) {
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [emergency, setEmergency] = useState(false);
  const phoneRef = useRef<HTMLInputElement>(null);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!phone.trim() || !name.trim()) return;
    onSubmit(phone.trim(), name.trim(), emergency, () => {
      setPhone("");
      setName("");
      setEmergency(false);
      phoneRef.current?.focus();
    });
  }

  const inputClass =
    "flex-1 rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-3 py-2 text-sm text-[#2c2316] placeholder:text-[#c4baa8] transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-[3px] focus:ring-[#c27d0e]/12";

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-[1fr_1fr_auto]">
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
      <label className="flex items-center gap-2 text-xs text-[#8c7e6e]">
        <input
          type="checkbox"
          checked={emergency}
          onChange={(e) => setEmergency(e.target.checked)}
          className="h-3.5 w-3.5 rounded border-[#d5cec2] text-[#c27d0e] focus:ring-[#c27d0e]/30"
        />
        Emergency contact (can call any hour, bypassing the schedule)
      </label>
      {error && <ErrorNote message={error.message} />}
    </form>
  );
}

function ContactsCard({ did, allowAll }: { did: string; allowAll: boolean }) {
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
  const { setEmergency, isPending: isSettingEmergency } =
    useSetContactEmergency(did);
  const {
    setAllowAllCallers,
    isPending: allowPending,
    error: allowError,
  } = useSetAllowAllCallers(did);

  return (
    <div className={PANEL + " flex h-full flex-col"}>
      {/* Allowed Contacts */}
      <div className="flex-1 p-6">
        <div className="mb-5 flex items-center justify-between">
          <SectionLabel label="Allowed Contacts" />
          {data && (
            <span className="rounded-full bg-[#f0ece4] px-2.5 py-0.5 font-mono text-[10px] font-medium text-[#8c7e6e]">
              {data.total}
            </span>
          )}
        </div>

        <AddContactForm
          onSubmit={(phone, name, emergency, onSuccess) =>
            addContact(
              { phone_number: phone, display_name: name, emergency },
              { onSuccess },
            )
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
                onSetEmergency={(contactId, emergency) =>
                  setEmergency({ contactId, emergency })
                }
                isSettingEmergency={isSettingEmergency}
              />
            ))}
          </div>
        )}

        {removeError && <ErrorNote message={removeError.message} />}
      </div>

      <div className="mx-6 border-t border-[#e0d8ca]/60" />

      {/* Caller Bypass */}
      <div className="p-6">
        <div className="flex items-center justify-between">
          <SectionLabel
            label="Caller Bypass"
            sub="Allow all callers through (not just contacts)"
          />
          <RockerToggle
            checked={allowAll}
            onChange={(val) => setAllowAllCallers(val)}
            disabled={allowPending}
          />
        </div>
        {allowAll && (
          <div className="mt-4 flex items-center gap-2 rounded-lg border border-[#e0d4b8] bg-[#fdf8ee] px-3 py-2">
            <span className="text-xs text-[#9b6411]">
              All callers will ring through. Time schedules still apply.
            </span>
          </div>
        )}
        {allowError && <ErrorNote message={allowError.message} />}
      </div>
    </div>
  );
}

/* ---- Schedule + After Hours ---- */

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

      <div className="grid grid-cols-2 gap-3 sm:flex sm:items-center sm:gap-4">
        <label className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#b0a494]">
            From
          </span>
          <input
            type="time"
            value={schedule.active_start}
            onChange={(e) =>
              onChange({ ...schedule, active_start: e.target.value })
            }
            className="time-input w-full"
          />
        </label>
        <label className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#b0a494]">
            Until
          </span>
          <input
            type="time"
            value={schedule.active_end}
            onChange={(e) =>
              onChange({ ...schedule, active_end: e.target.value })
            }
            className="time-input w-full"
          />
        </label>
      </div>
    </div>
  );
}

function TimezoneSelector({
  did,
  timezone,
}: {
  did: string;
  timezone: string;
}) {
  const { data: zones } = useSupportedTimezones(did);
  const { setTimezone, isPending, error } = useSetTimezone(did);

  return (
    <div className="mb-5">
      <SectionLabel
        label="Phone Timezone"
        sub="Schedules use this phone's local time"
      />
      <select
        value={timezone}
        disabled={isPending}
        onChange={(e) => setTimezone(e.target.value)}
        className="mt-2 w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-3 py-2 text-sm text-[#2c2316] focus:border-[#c27d0e] focus:outline-none focus:ring-[3px] focus:ring-[#c27d0e]/12 disabled:opacity-50"
      >
        {/* Always show the current value even if the list is still loading */}
        {!zones?.some((z) => z.id === timezone) && (
          <option value={timezone}>{timezone}</option>
        )}
        {zones?.map((z) => (
          <option key={z.id} value={z.id}>
            {z.label}
          </option>
        ))}
      </select>
      {error && <ErrorNote message={error.message} />}
    </div>
  );
}

function ScheduleCard({
  did,
  currentSchedules,
  afterHoursAction,
  timezone,
}: {
  did: string;
  currentSchedules: ScheduleResponse[];
  afterHoursAction: "voicemail" | "busy";
  timezone: string;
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
  const {
    setAfterHoursAction,
    isPending: afterPending,
    error: afterError,
  } = useSetAfterHoursAction(did);

  // Auto-save: debounce time changes, save immediately on add/remove
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const saveSchedules = useCallback(
    (wd: ScheduleInput | null, we: ScheduleInput | null) => {
      const schedules: ScheduleInput[] = [];
      if (wd) schedules.push(wd);
      if (we) schedules.push(we);
      if (schedules.length > 0) {
        setSchedules(schedules);
      } else {
        removeSchedules();
      }
    },
    [setSchedules, removeSchedules],
  );

  const debouncedSave = useCallback(
    (wd: ScheduleInput | null, we: ScheduleInput | null) => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => saveSchedules(wd, we), 600);
    },
    [saveSchedules],
  );

  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  function handleWeekdayChange(updated: ScheduleInput) {
    setWeekday(updated);
    debouncedSave(updated, weekend);
  }

  function handleWeekendChange(updated: ScheduleInput) {
    setWeekend(updated);
    debouncedSave(weekday, updated);
  }

  function handleAddWeekday() {
    setWeekday(EMPTY_WEEKDAY);
    saveSchedules(EMPTY_WEEKDAY, weekend);
  }

  function handleAddWeekend() {
    setWeekend(EMPTY_WEEKEND);
    saveSchedules(weekday, EMPTY_WEEKEND);
  }

  function handleRemoveWeekday() {
    setWeekday(null);
    saveSchedules(null, weekend);
  }

  function handleRemoveWeekend() {
    setWeekend(null);
    saveSchedules(weekday, null);
  }

  return (
    <div className={PANEL}>
      {/* Active Hours */}
      <div className="p-6">
        <TimezoneSelector did={did} timezone={timezone} />
        <div className="mb-5 flex items-center justify-between">
          <SectionLabel
            label="Active Hours"
            sub="When the phone accepts calls"
          />
          {(isPending || isRemoving) && (
            <span className="text-[10px] font-medium text-[#b0a494]">
              Saving…
            </span>
          )}
        </div>

        <div className="mb-4 flex gap-2">
          {!weekday && (
            <button
              type="button"
              onClick={handleAddWeekday}
              className="rounded-lg border-[1.5px] border-dashed border-[#d5cec2] px-3.5 py-2 text-xs font-medium text-[#8c7e6e] transition-all hover:border-[#c27d0e] hover:text-[#9b6411]"
            >
              + Weekday
            </button>
          )}
          {!weekend && (
            <button
              type="button"
              onClick={handleAddWeekend}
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
              onChange={handleWeekdayChange}
              onRemove={handleRemoveWeekday}
            />
          )}
          {weekend && (
            <ScheduleRow
              schedule={weekend}
              onChange={handleWeekendChange}
              onRemove={handleRemoveWeekend}
            />
          )}
        </div>

        {error && <ErrorNote message={error.message} />}
        {removeError && <ErrorNote message={removeError.message} />}
      </div>

      <div className="mx-6 border-t border-[#e0d8ca]/60" />

      {/* After Hours */}
      <div className="p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <SectionLabel
            label="After Hours"
            sub="Response for calls outside active hours"
          />
          <div className="flex overflow-hidden rounded-lg border-[1.5px] border-[#e0d8ca]">
            <button
              type="button"
              onClick={() => setAfterHoursAction("voicemail")}
              disabled={afterPending}
              className={`flex-1 px-3.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 sm:flex-none ${
                afterHoursAction === "voicemail"
                  ? "bg-[#2c2316] text-[#f0ece4]"
                  : "bg-[#faf7f2] text-[#8c7e6e] hover:bg-[#f0ece4]"
              }`}
            >
              Voicemail
            </button>
            <button
              type="button"
              onClick={() => setAfterHoursAction("busy")}
              disabled={afterPending}
              className={`flex-1 border-l-[1.5px] border-[#e0d8ca] px-3.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 sm:flex-none ${
                afterHoursAction === "busy"
                  ? "bg-[#2c2316] text-[#f0ece4]"
                  : "bg-[#faf7f2] text-[#8c7e6e] hover:bg-[#f0ece4]"
              }`}
            >
              Busy Signal
            </button>
          </div>
        </div>
        {afterError && <ErrorNote message={afterError.message} />}
      </div>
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
  const { user } = useAuth();
  const hasCredentials = user?.has_provider_connection ?? false;
  const { selectedDid: did = "" } = useSelectedPhone();
  const {
    data: controls,
    isLoading,
    isError,
    error,
    isNotConfigured,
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

  if (!hasCredentials) {
    return (
      <div className="relative min-h-screen bg-[#f5f2ec] p-4 font-sans sm:p-8">
        <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />
        <div className="relative">
          <div className="mb-6">
            <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
              Parental Controls
            </h1>
            <p className="mt-1 text-sm text-[#8c7e6e]">
              Manage allowed contacts, schedules, and call rules
            </p>
            <div className="mt-3 flex items-center gap-2">
              <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
              <div className="h-px flex-1 bg-[#e0d8ca]" />
            </div>
          </div>
          <SetupRequired description="Connect your VoIP.ms account to manage parental controls." />
        </div>
      </div>
    );
  }

  if (!did) {
    return (
      <div className="min-h-screen bg-[#f5f2ec] p-4 font-sans sm:p-8">
        <p className="text-sm text-[#8c7e6e]">No phone number specified.</p>
      </div>
    );
  }

  return (
    <div className="relative min-h-screen bg-[#f5f2ec] font-sans">
      {/* Subtle texture overlay */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-30" />

      <div className="relative p-4 sm:p-8">
        {/* Header with master switch */}
        <header className="mb-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
                Parental Controls
              </h1>
              <p className="mt-1 text-sm text-[#8c7e6e]">
                Manage restrictions for{" "}
                <span className="font-mono text-[13px] text-[#b0a494]">
                  {formatPhoneNumber(did)}
                </span>
              </p>
            </div>

            {/* Master switch in header */}
            {controls && (
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-2">
                  <div className="relative flex items-center justify-center">
                    <span
                      className={`block h-2.5 w-2.5 rounded-full ${
                        controls.enabled ? "bg-[#2d7a4f]" : "bg-[#c4baa8]"
                      }`}
                      style={
                        controls.enabled
                          ? {
                              animation:
                                "statusPulse 2.5s ease-in-out infinite",
                            }
                          : undefined
                      }
                    />
                    {controls.enabled && (
                      <span className="absolute h-2.5 w-2.5 animate-ping rounded-full bg-[#2d7a4f] opacity-20" />
                    )}
                  </div>
                  <span
                    className={`text-sm font-semibold tracking-tight ${
                      controls.enabled ? "text-[#2d7a4f]" : "text-[#a09484]"
                    }`}
                  >
                    {controls.enabled ? "Protected" : "Inactive"}
                  </span>
                </div>

                {controls.enabled ? (
                  <button
                    type="button"
                    onClick={() => disable()}
                    disabled={isDisabling}
                    className="rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1.5 text-xs font-medium text-[#8c7e6e] transition-all hover:border-[#b83d2e]/30 hover:text-[#b83d2e] active:scale-[0.97] disabled:opacity-40"
                  >
                    {isDisabling ? "..." : "Disable"}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => enable({})}
                    disabled={isEnabling}
                    className="rounded-lg bg-[#c27d0e] px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-40"
                  >
                    {isEnabling ? "..." : "Enable"}
                  </button>
                )}
              </div>
            )}
          </div>

          {disableError && (
            <div className="mt-2">
              <ErrorNote message={disableError.message} />
            </div>
          )}

          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </header>

        {/* Loading */}
        {isLoading && (
          <div className="grid gap-5 lg:grid-cols-2">
            {[...Array(2)].map((_, i) => (
              <div
                key={i}
                className="h-48 animate-pulse rounded-2xl bg-[#ece6da]/60"
                style={{ animationDelay: `${i * 100}ms` }}
              />
            ))}
          </div>
        )}

        {/* Error — not configured (404) → show enable form */}
        {isNotConfigured && (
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
        {isError && !isNotConfigured && (
          <div className="pc-panel rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] p-6">
            <p className="text-sm font-medium text-[#b83d2e]">
              Unable to load parental controls
            </p>
            <p className="mt-1 text-xs text-[#c4756a]">{error?.message}</p>
          </div>
        )}

        {/* Controls loaded */}
        {controls && (
          <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2">
            {/* Schedule — always first */}
            <div className="order-1">
              <ScheduleCard
                did={did}
                currentSchedules={controls.schedules}
                afterHoursAction={controls.after_hours_action}
                timezone={controls.timezone}
              />
            </div>

            {/* Contacts — second on mobile, right column on desktop */}
            <div className="order-2 flex flex-col lg:row-span-2">
              <div className="flex-1">
                <ContactsCard did={did} allowAll={controls.allow_all_callers} />
              </div>
            </div>

            {/* International — last on mobile, below schedule on desktop */}
            <div className="order-3">
              <InternationalCallsCard
                did={did}
                lockIntl={controls.lock_international}
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
