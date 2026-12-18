"""Tests for parental controls anomaly checks in snapshot repository."""

from datetime import time

from app.models.call_policy import CallPolicy, PolicyWindow
from app.models.parental_controls import AfterHoursAction, ScheduleType
from app.repositories.voipms.snapshot import (
    _check_missing_filtering_rules,
    _check_missing_time_conditions,
    _check_routing_config_drift,
    _check_tc_schedule_mismatch,
    _check_voicemail_missing,
)


def _base_data() -> dict:
    """Minimal snapshot data dict for anomaly checks."""
    return {
        "did_config": {
            "did": "5551234567",
            "routing": "account:100000_VoIP",
        },
        "caller_id_filters": [],
        "time_conditions": [],
        "voicemails": [],
    }


def _window(row: dict) -> PolicyWindow | None:
    """The policy's window for a schedule row; ``None`` for a row whose
    times don't parse (the other checks' unreadable-row cases)."""
    try:
        start = time.fromisoformat(row["active_start"])
        end = time.fromisoformat(row["active_end"])
    except ValueError:
        return None
    return PolicyWindow(ScheduleType(row["schedule_type"]), start, end)


def _pc_context(
    *,
    enabled: bool = True,
    allow_all: bool = False,
    sub_id: str = "100000_VoIP",
    vm_id: str = "100",
    timezone: str = "America/New_York",
    after_hours: str = "voicemail",
    contacts: list | None = None,
    schedules: list | None = None,
) -> dict:
    """The context ``SnapshotService._build_pc_context`` builds: the policy
    and window refs the drift check plans from, and the rows' fields the
    other checks read."""
    schedules = schedules or []
    policy = CallPolicy(
        number="5551234567",
        line_ref=sub_id,
        voicemail_ref=vm_id,
        timezone=timezone,
        enabled=enabled,
        allow_all_callers=allow_all,
        after_hours=AfterHoursAction(after_hours),
        lock_international=True,
        contacts=(),
        windows=tuple(_window(s) for s in schedules if _window(s) is not None),
    )
    return {
        "policy": policy,
        "window_refs": {
            ScheduleType(s["schedule_type"]): s["provider_ref"] for s in schedules
        },
        "enabled": enabled,
        "voicemail_id": vm_id,
        "allow_all_callers": allow_all,
        "after_hours_action": after_hours,
        "timezone": timezone,
        "contacts": contacts or [],
        "schedules": schedules,
    }


# --- routing_config_drift ---


class TestRoutingConfigDrift:
    def test_no_context_no_flag(self):
        assert _check_routing_config_drift(_base_data(), None) is None

    def test_disabled_no_flag(self):
        ctx = _pc_context(enabled=False)
        assert _check_routing_config_drift(_base_data(), ctx) is None

    def test_allow_all_correct_routing(self):
        ctx = _pc_context(allow_all=True)
        data = _base_data()
        data["did_config"]["routing"] = "account:100000_VoIP"
        assert _check_routing_config_drift(data, ctx) is None

    def test_allow_all_wrong_routing(self):
        ctx = _pc_context(allow_all=True)
        data = _base_data()
        data["did_config"]["routing"] = "vm:100"
        flag = _check_routing_config_drift(data, ctx)
        assert flag is not None
        assert flag.id == "routing_config_drift"
        assert flag.actionable is True

    def test_filtering_correct_vm_routing(self):
        ctx = _pc_context(allow_all=False)
        data = _base_data()
        data["did_config"]["routing"] = "vm:100"
        assert _check_routing_config_drift(data, ctx) is None

    def test_filtering_wrong_routing(self):
        ctx = _pc_context(allow_all=False)
        data = _base_data()
        data["did_config"]["routing"] = "account:100000_VoIP"
        flag = _check_routing_config_drift(data, ctx)
        assert flag is not None
        assert flag.id == "routing_config_drift"

    def test_schedule_correct_tc_routing(self):
        ctx = _pc_context(
            allow_all=True,
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ],
        )
        data = _base_data()
        data["did_config"]["routing"] = "tc:10"
        assert _check_routing_config_drift(data, ctx) is None

    def test_schedule_wrong_tc_routing(self):
        ctx = _pc_context(
            allow_all=True,
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ],
        )
        data = _base_data()
        data["did_config"]["routing"] = "tc:99"
        flag = _check_routing_config_drift(data, ctx)
        assert flag is not None
        assert flag.id == "routing_config_drift"

    def test_list_enforced_with_hours_expects_voicemail(self):
        """The number is what an unlisted caller meets: voicemail, hours or not."""
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["did_config"]["routing"] = "vm:100"
        assert _check_routing_config_drift(data, ctx) is None

    def test_list_enforced_with_busy_chosen_expects_busy(self):
        ctx = _pc_context(after_hours="busy")
        data = _base_data()
        data["did_config"]["routing"] = "sys:busy"
        assert _check_routing_config_drift(data, ctx) is None
        data["did_config"]["routing"] = "vm:100"
        assert _check_routing_config_drift(data, ctx) is not None

    def test_list_enforced_but_number_still_leads_to_the_hours(self):
        """How the app routed such a number before: anyone rings during hours."""
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["did_config"]["routing"] = "tc:10"
        flag = _check_routing_config_drift(data, ctx)
        assert flag is not None
        assert flag.id == "routing_config_drift"
        assert flag.actionable is True
        assert "anyone can ring it" in flag.detail

    def test_an_unknown_entry_condition_is_not_flagged(self):
        """Kept rule (§10): anyone allowed, hours set, entry id not stored."""
        ctx = _pc_context(
            allow_all=True,
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ],
        )
        data = _base_data()
        data["did_config"]["routing"] = "tc:99"
        assert _check_routing_config_drift(data, ctx) is None

    def _empty_window(self, *, allow_all: bool) -> dict:
        """A legacy row with start == end, which ``plan`` refuses."""
        return _pc_context(
            allow_all=allow_all,
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "08:00",
                }
            ],
        )

    def test_an_empty_window_still_checks_the_enforced_list(self):
        ctx = self._empty_window(allow_all=False)
        data = _base_data()
        data["did_config"]["routing"] = "vm:100"
        assert _check_routing_config_drift(data, ctx) is None
        data["did_config"]["routing"] = "account:100000_VoIP"
        assert _check_routing_config_drift(data, ctx) is not None

    def test_an_empty_window_with_anyone_allowed_is_not_checked(self):
        ctx = self._empty_window(allow_all=True)
        data = _base_data()
        data["did_config"]["routing"] = "tc:99"
        assert _check_routing_config_drift(data, ctx) is None

    def test_a_context_without_a_policy_is_not_checked(self):
        ctx = _pc_context()
        del ctx["policy"]
        data = _base_data()
        data["did_config"]["routing"] = "tc:99"
        assert _check_routing_config_drift(data, ctx) is None

    def test_two_schedules_uses_weekday_tc(self):
        ctx = _pc_context(
            allow_all=True,
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                },
                {
                    "schedule_type": "weekend",
                    "provider_ref": "11",
                    "active_start": "09:00",
                    "active_end": "21:00",
                },
            ],
        )
        data = _base_data()
        data["did_config"]["routing"] = "tc:10"
        assert _check_routing_config_drift(data, ctx) is None


# --- missing_filtering_rules ---


class TestMissingFilteringRules:
    def test_no_context_no_flag(self):
        assert _check_missing_filtering_rules(_base_data(), None) is None

    def test_all_contacts_have_rules(self):
        ctx = _pc_context(
            contacts=[
                {"phone_number": "5550001", "provider_ref": "1"},
                {"phone_number": "5550002", "provider_ref": "2"},
            ]
        )
        data = _base_data()
        data["caller_id_filters"] = [
            {"filtering": "1", "callerid": "5550001"},
            {"filtering": "2", "callerid": "5550002"},
        ]
        assert _check_missing_filtering_rules(data, ctx) is None

    def test_missing_rule_flags(self):
        ctx = _pc_context(
            contacts=[
                {"phone_number": "5550001", "provider_ref": "1"},
                {"phone_number": "5550002", "provider_ref": "2"},
                {"phone_number": "5550003", "provider_ref": "3"},
            ]
        )
        data = _base_data()
        data["caller_id_filters"] = [
            {"filtering": "1", "callerid": "5550001"},
            {"filtering": "2", "callerid": "5550002"},
        ]
        flag = _check_missing_filtering_rules(data, ctx)
        assert flag is not None
        assert flag.id == "missing_filtering_rules"
        assert "1 contact" in flag.detail

    def test_no_contacts_no_flag(self):
        ctx = _pc_context(contacts=[])
        assert _check_missing_filtering_rules(_base_data(), ctx) is None


# --- missing_time_conditions ---


class TestMissingTimeConditions:
    def test_no_schedules_no_flag(self):
        ctx = _pc_context(schedules=[])
        assert _check_missing_time_conditions(_base_data(), ctx) is None

    def test_tc_exists(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = [{"timecondition": "10", "name": "HB_weekday"}]
        assert _check_missing_time_conditions(data, ctx) is None

    def test_tc_missing_flags(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = []
        flag = _check_missing_time_conditions(data, ctx)
        assert flag is not None
        assert flag.id == "missing_time_conditions"
        assert "weekday" in flag.detail


# --- voicemail_missing ---


class TestVoicemailMissing:
    def test_vm_exists(self):
        ctx = _pc_context(vm_id="100")
        data = _base_data()
        data["voicemails"] = [{"mailbox": "100", "name": "HowdyBox"}]
        assert _check_voicemail_missing(data, ctx) is None

    def test_vm_missing_flags(self):
        ctx = _pc_context(vm_id="100")
        data = _base_data()
        data["voicemails"] = [{"mailbox": "200", "name": "Other"}]
        flag = _check_voicemail_missing(data, ctx)
        assert flag is not None
        assert flag.id == "voicemail_missing"

    def test_no_vm_id_no_flag(self):
        ctx = _pc_context(vm_id="")
        assert _check_voicemail_missing(_base_data(), ctx) is None


# --- tc_schedule_mismatch ---


class TestTcScheduleMismatch:
    def test_matching_times(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "8",
                "startminute": "0",
                "endhour": "20",
                "endminute": "0",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_mismatched_times(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "9",
                "startminute": "0",
                "endhour": "21",
                "endminute": "0",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        flag = _check_tc_schedule_mismatch(data, ctx)
        assert flag is not None
        assert flag.id == "tc_schedule_mismatch"
        assert "weekday" in flag.detail

    def test_no_schedules_no_flag(self):
        ctx = _pc_context(schedules=[])
        assert _check_tc_schedule_mismatch(_base_data(), ctx) is None

    def test_tc_not_found_no_flag(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = []
        # TC not found → handled by missing_time_conditions, not here
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_mountain_line_shifted_tc_no_flag(self):
        # A Mountain (America/Denver) line's DB window is stored line-local, but
        # VoIP.ms enforces TCs in US Eastern — so the pushed TC is legitimately
        # +2h. The check must convert before comparing and NOT flag this.
        ctx = _pc_context(
            timezone="America/Denver",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "07:00",
                    "active_end": "20:30",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "9",
                "startminute": "0",
                "endhour": "22",
                "endminute": "30",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_mountain_line_genuine_edit_flags(self):
        # Same Mountain line, but the TC hours are NOT the expected +2h shift —
        # a real out-of-band edit that should still be flagged.
        ctx = _pc_context(
            timezone="America/Denver",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "07:00",
                    "active_end": "20:30",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "11",
                "startminute": "0",
                "endhour": "22",
                "endminute": "30",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        flag = _check_tc_schedule_mismatch(data, ctx)
        assert flag is not None
        assert flag.id == "tc_schedule_mismatch"
        # Detail reports the converted (reference-clock) DB value, not raw local.
        assert "09:00" in flag.detail

    def test_half_hour_offset_zone_converts_minutes_no_flag(self):
        # Newfoundland is a stable Eastern+1:30, so the conversion must carry
        # minutes: 07:00 -> 05:30 ET, 20:30 -> 19:00 ET. A regression that
        # dropped minutes would shift these and falsely flag.
        ctx = _pc_context(
            timezone="America/St_Johns",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "07:00",
                    "active_end": "20:30",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "5",
                "startminute": "30",
                "endhour": "19",
                "endminute": "0",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_blank_timezone_falls_back_to_eastern_identity(self):
        # A blank/missing timezone must degrade to an identity conversion so
        # Eastern lines (and pre-fix contexts) are never falsely flagged.
        ctx = _pc_context(
            timezone="",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "8",
                "startminute": "0",
                "endhour": "20",
                "endminute": "0",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_overnight_window_pushed_as_two_ranges_no_flag(self):
        # 19:00-07:00 on weeknights is pushed as an evening range (Mon-Fri)
        # and a morning range (Tue-Sat) in one condition.
        ctx = _pc_context(
            timezone="America/New_York",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "19:00",
                    "active_end": "07:00",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "19;0",
                "startminute": "0;0",
                "endhour": "23;7",
                "endminute": "59;0",
                "weekdaystart": "mon;tue",
                "weekdayend": "fri;sat",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_overnight_window_with_one_range_flags(self):
        # The same window with only its evening half at the carrier would
        # leave the phone silent after midnight: flagged, both sides shown.
        ctx = _pc_context(
            timezone="America/New_York",
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "19:00",
                    "active_end": "07:00",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "19",
                "startminute": "0",
                "endhour": "23",
                "endminute": "59",
                "weekdaystart": "mon",
                "weekdayend": "fri",
            }
        ]
        flag = _check_tc_schedule_mismatch(data, ctx)
        assert flag is not None
        assert "tue-sat 00:00-07:00" in flag.detail
        assert "VoIP.ms=mon-fri 19:00-23:59" in flag.detail

    def test_conversion_only_overnight_window_no_flag(self):
        # Denver 16:00-22:30 is 18:00-00:30 Eastern: split at midnight.
        ctx = _pc_context(
            timezone="America/Denver",
            schedules=[
                {
                    "schedule_type": "weekend",
                    "provider_ref": "11",
                    "active_start": "16:00",
                    "active_end": "22:30",
                }
            ],
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "11",
                "starthour": "18;00;00",
                "startminute": "00;00;00",
                "endhour": "23;00;00",
                "endminute": "59;30;30",
                "weekdaystart": "sat;mon;sun",
                "weekdayend": "sun;mon;sun",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is None

    def test_changed_days_flag(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "08:00",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = [
            {
                "timecondition": "10",
                "starthour": "8",
                "startminute": "0",
                "endhour": "20",
                "endminute": "0",
                "weekdaystart": "mon",
                "weekdayend": "sat",
            }
        ]
        assert _check_tc_schedule_mismatch(data, ctx) is not None

    def test_unreadable_db_row_flags_without_raising(self):
        ctx = _pc_context(
            schedules=[
                {
                    "schedule_type": "weekday",
                    "provider_ref": "10",
                    "active_start": "bad",
                    "active_end": "20:00",
                }
            ]
        )
        data = _base_data()
        data["time_conditions"] = [{"timecondition": "10", "starthour": "8"}]
        flag = _check_tc_schedule_mismatch(data, ctx)
        assert flag is not None
        assert "bad-20:00" in flag.detail
