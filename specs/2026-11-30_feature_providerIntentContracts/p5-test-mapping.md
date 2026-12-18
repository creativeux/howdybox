# WS8b P5: test_parental_controls_service.py restructure — test mapping

Recount of call-assertion sites in the old file (asserts on the mocked VoIP.ms
client: `_client.*.assert_*`, `call_args`/`await_args` kwargs, routing strings,
`_number()`/`_filters()`, call order): **94 assertion lines in 42 of the 78 tests**
(36 tests made no assertion on client calls).

Keys: **S** = `backend/tests/test_parental_controls_service.py` (new, RecordingCallPolicy);
**A** = `backend/tests/test_voipms_call_policy.py` (adapter vs devtools mock world; existing or new);
**P** = parity scenario (`tests/parity/test_call_policy_parity.py`, baselines pin every
VoIP.ms call + params); **B** = behaviour test (`tests/behaviour/test_call_policy_behaviour.py`);
**R** = `tests/test_voipms_parental_controls_repository.py` (policy commands).

| # | Old test | Where its assertions live now |
|---|---|---|
| 1 | TestParseTime::test_valid | S TestParseTime::test_valid |
| 2 | TestParseTime::test_midnight | S TestParseTime::test_midnight |
| 3 | TestParseTime::test_invalid_format | S TestParseTime::test_invalid_format |
| 4 | TestParseTime::test_invalid_values | S TestParseTime::test_invalid_values |
| 5 | TestParseTime::test_non_numeric | S TestParseTime::test_non_numeric |
| 6 | TestEnableControls::test_enable_new | S TestFirstEnable::test_attaches_the_line_then_reconciles_the_whole_policy (attach_line + reconcile, status); A TestEnableSends::test_routes_to_the_box_and_locks_the_line_it_found (setSubAccount id + lock_international="1", DID routing); P enable_first_one_box |
| 7 | TestEnableControls::test_a_new_phone_starts_on_the_given_timezone_if_supported | S TestFirstEnable::test_a_new_phone_starts_on_the_given_timezone_if_supported (same parametrization, + desired.timezone) |
| 8 | TestEnableControls::test_turning_back_on_keeps_the_chosen_timezone | S TestReenable::test_turning_back_on_keeps_the_chosen_timezone |
| 9 | TestEnableControls::test_enable_with_explicit_voicemail | S TestFirstEnable::test_a_requested_box_is_passed_and_recorded; A TestEnableSends::test_a_requested_box_is_checked_against_the_listing (getVoicemails called); P enable_first_explicit_box |
| 10 | TestEnableControls::test_enable_with_unknown_voicemail_is_rejected | S TestFirstEnable::test_an_attach_failure_writes_nothing[UnknownVoicemailError] (no write, no row); A TestAttachLine::test_a_requested_box_must_be_the_households (existing); P enable_first_explicit_box_not_ours |
| 11 | TestEnableControls::test_enable_already_enabled_raises | S TestFirstEnable::test_already_enabled_is_refused_without_a_provider_call |
| 12 | TestEnableControls::test_enable_auto_creates_voicemail | A TestAttachLine::test_no_box_creates_one (existing); P enable_first_auto_box, enable_first_box_number_taken |
| 13 | TestEnableControls::test_enable_multiple_voicemails_raises | S TestFirstEnable::test_an_attach_failure_writes_nothing[MultipleVoicemailsError]; A TestAttachLine::test_several_boxes_need_a_choice (existing) |
| 14 | TestEnableControls::test_enable_rollback_on_voipms_error | S TestFirstEnable::test_a_failure_leaves_no_row_and_restores_nothing[False/True]; P enable_first_fails_at_set_sub_account; B test_b12_first_enable_failure_leaves_the_line_ringing |
| 15 | TestEnableControls::test_enable_resolves_via_callerid_fallback | A TestEnableSends::test_finds_the_line_by_caller_id_when_the_number_is_elsewhere (new); R TestResolveSubAccount::test_fallback_by_callerid |
| 16 | TestEnableControls::test_enable_no_matching_sub_account_raises | A TestEnableSends::test_no_line_with_the_numbers_caller_id_is_refused (new); S TestFirstEnable::test_an_attach_failure_writes_nothing[ValueError] |
| 17 | TestDisableControls::test_disable | S TestDisable::test_reconciles_the_policy_with_controls_off |
| 18 | TestDisableControls::test_disable_not_configured_raises | S TestDisable::test_not_configured |
| 19 | TestDisableControls::test_disable_already_disabled_raises | S TestDisable::test_already_disabled (+ no provider call) |
| 20 | TestContacts::test_add_contact | S TestAddContact::test_applies_the_new_contact_then_stores_its_row_and_handle; A TestContactSends::test_a_new_contacts_filter (one setCallerIDFiltering create); P add_contact |
| 21 | TestContacts::test_add_contact_normalizes_phone | S TestAddContact::test_the_number_is_normalised_before_it_is_applied |
| 22 | TestContacts::test_add_duplicate_raises | S TestAddContact::test_a_duplicate_is_refused_without_a_provider_call |
| 23 | TestContacts::test_add_contact_not_configured_raises | S TestAddContact::test_not_configured |
| 24 | TestContacts::test_get_contacts | S TestAddContact::test_get_contacts |
| 25 | TestContacts::test_remove_contact | S TestRemoveContact::test_applies_the_policy_without_the_contact; P remove_contact (delCallerIDFiltering) |
| 26 | TestContacts::test_remove_contact_wrong_did_raises | S TestRemoveContact::test_a_contact_of_another_line_is_not_found |
| 27 | TestSchedules::test_set_weekday_schedule | S TestSetSchedules::test_applies_the_hours_then_stores_the_windows_and_handles |
| 28 | TestSchedules::test_set_duplicate_type_raises | S TestSetSchedules::test_a_duplicate_type_is_refused_before_any_write |
| 29 | TestSchedules::test_overnight_window_is_pushed_as_evening_and_morning | S TestSetSchedules::test_an_overnight_window_is_stored_and_stated_as_entered; A TestHoursSends::test_an_overnight_window_is_one_condition_evening_and_morning (all 6 TC fields); P schedules_overnight |
| 30 | TestSchedules::test_empty_window_raises_without_writes | S TestSetSchedules::test_an_empty_window_is_refused_before_any_write (no provider call); A TestPlan::test_an_empty_window_is_refused (existing); B test_b11 |
| 31 | TestSchedules::test_overnight_weekday_and_weekend_chain | A TestHoursSends::test_two_overnight_windows_chain_weekend_first (names, sat;mon;sun ranges, hours, nomatch tc:<weekend>, 2 creates) |
| 32 | TestSchedules::test_not_configured_raises | S TestSetSchedules::test_not_configured |
| 33 | TestSchedules::test_remove_schedules | S TestRemoveSchedules::test_applies_the_hours_without_windows; A TestHoursSends::test_removing_hours_points_filters_at_the_phone_before_the_delete (delTimeCondition) |
| 34 | TestSetAllowAllCallers::test_allow_all_routes_to_account_no_schedules | S TestAllowAllCallers::test_while_on_admission_is_applied; A TestAdmissionSends::test_without_windows_only_the_number_is_routed[True] (only setDIDRouting, account:) |
| 35 | TestSetAllowAllCallers::test_allow_all_false_routes_to_vm | S TestAllowAllCallers::test_while_on_admission_is_applied (second half); A TestAdmissionSends::test_without_windows_only_the_number_is_routed[False] (vm:101) |
| 36 | TestSetAllowAllCallers::test_not_configured_raises | S TestAllowAllCallers::test_not_configured |
| 37 | TestSetAllowAllCallers::test_hours_do_not_let_unlisted_callers_through | A TestHoursSends::test_two_windows_chain_and_the_number_enters_the_weekday_one[False] (number vm:101 with hours); A TestPlan::test_list_enforced_holds_unlisted_callers (existing); B test_b3 |
| 38 | TestSetAllowAllCallers::test_hours_apply_to_everyone_when_anyone_may_call | A TestHoursSends::test_two_windows_chain_and_the_number_enters_the_weekday_one[True]; A TestPlan::test_allow_all_enters_the_weekday_condition (existing) |
| 39 | TestSetAllowAllCallers::test_switching_the_list_re_routes_the_number_with_hours_set | A TestAdmissionSends::test_with_known_windows_the_hours_are_not_rebuilt[True/False] (tc:/vm:101, ops == [setDIDRouting] so no TC set/del); P allow_all_with_windows |
| 40 | TestSetAllowAllCallers::test_remove_schedules_respects_allow_all | A TestHoursSends::test_the_after_hours_choice_without_windows_routes_the_number[BUSY-True] (no windows + allow-all → account:); A TestPlan::test_an_empty_entry_ref_reads_as_no_windows; P remove_schedules_* |
| 41 | TestSetLockInternational::test_unlock_international | S TestLockInternational::test_applies_the_lock_whether_on_or_off; A TestOffAndLockSends::test_the_lock_is_sent_with_the_lines_config[False-0] |
| 42 | TestSetLockInternational::test_relock_international | S TestLockInternational::test_applies_the_lock_whether_on_or_off (second half); A TestOffAndLockSends::test_the_lock_is_sent_with_the_lines_config[True-1]; P lock_international_off_then_on |
| 43 | TestSetLockInternational::test_not_configured_raises | S TestLockInternational::test_not_configured |
| 44 | TestSetLockInternational::test_voipms_error_rolls_back | S TestLockInternational::test_a_failure_keeps_the_line_locked; P lock_international_fails |
| 45 | TestSetAfterHoursAction::test_set_after_hours_action | S TestAfterHoursAction::test_while_on_the_hours_are_applied; A TestHoursSends::test_the_after_hours_choice_without_windows_routes_the_number[VOICEMAIL/BUSY] (vm:101 / sys:busy) |
| 46 | TestSetAfterHoursAction::test_the_choice_does_not_apply_when_anyone_may_call | A TestHoursSends::test_the_after_hours_choice_without_windows_routes_the_number[BUSY-True-account] |
| 47 | TestSetAfterHoursAction::test_set_after_hours_action_not_configured | S TestAfterHoursAction::test_not_configured |
| 48 | TestSetAfterHoursAction::test_set_after_hours_action_with_schedules | S TestAfterHoursAction::test_while_on_the_hours_are_applied (apply HOURS); A TestHoursSends::test_the_after_hours_choice_with_windows_remakes_them (del + set, nomatch sys:busy); P after_hours_with_windows |
| 49 | TestWeekdayWeekendTCChaining::test_weekday_weekend_tc_chaining | A TestHoursSends::test_two_windows_chain_and_the_number_enters_the_weekday_one[False/True] (wd nomatch tc:<we>, vm:101 then tc:<wd>, distinct ids, order == [set, set]); A TestHoursSends::test_a_re_save_deletes_each_condition_before_making_it_again (del-before-set); P schedules_two_windows |
| 50 | TestSyncConfig::test_sync_config_repushes_empty_filtering | S TestSyncConfig::test_a_contact_without_a_handle_gets_the_one_returned; A TestContactSends::test_sync_makes_a_filter_for_a_contact_without_one (exactly one create); B test_b13_* |
| 51 | TestDisableRollback::test_disable_rollback_on_voipms_error | S TestDisable::test_a_failure_before_any_write_keeps_the_stored_handles, ::test_a_failure_keeps_controls_on_and_the_reported_handles; P disable_fails_at_second_time_condition_delete |
| 52 | TestReenableControls::test_reenable_reuses_voicemail_id | S TestReenable::test_reuses_the_recorded_box_and_rebuilds_with_stored_handles (recorded_voicemail passed); A TestAttachLine::test_a_recorded_box_is_used_without_listing (existing: no getVoicemails) |
| 53 | TestScheduleTimezoneConversion::test_mountain_window_pushed_as_eastern | A TestHoursSends::test_a_denver_window_is_sent_on_the_eastern_clock (09/00/22/30, name); A TestPlan::test_names_fit_fifteen_characters (existing) |
| 54 | TestScheduleTimezoneConversion::test_window_crossing_midnight_after_conversion_is_split | A TestHoursSends::test_a_window_crossing_midnight_once_converted_is_split[VOICEMAIL] |
| 55 | TestScheduleTimezoneConversion::test_after_hours_change_splits_now_wrapping_window | A TestHoursSends::test_a_window_crossing_midnight_once_converted_is_split[BUSY] (18;00, mon;tue, nomatch sys:busy); S TestAfterHoursAction::test_while_on_the_hours_are_applied |
| 56 | TestScheduleTimezoneConversion::test_eastern_default_is_identity | A TestHoursSends::test_eastern_is_sent_as_entered |
| 57 | TestEmergencyContactRouting::test_emergency_contact_routes_to_account | A TestContactSends::test_a_new_contacts_filter[True-windows-account]; P add_emergency_contact |
| 58 | TestEmergencyContactRouting::test_allowed_contact_routes_to_weekday_tc | A TestContactSends::test_a_new_contacts_filter[False-windows-tc:wd] |
| 59 | TestEmergencyContactRouting::test_allowed_contact_no_schedule_routes_to_account | A TestContactSends::test_a_new_contacts_filter[False-no windows-account] |
| 60 | TestEmergencyContactRouting::test_toggle_emergency_repushes_filter | S TestSetContactEmergency::test_applies_the_changed_contact; A TestContactSends::test_an_emergency_toggle_re_routes_the_filter_in_place; P set_emergency_on |
| 61 | TestEmergencyContactRouting::test_schedule_change_refreshes_nonemergency_contact_filter | A TestHoursSends::test_new_hours_re_route_the_filters_in_place; P schedules_one_window |
| 62 | TestEmergencyContactRouting::test_set_emergency_rejects_contact_from_another_did | S TestSetContactEmergency::test_a_contact_of_another_line_is_not_found (+ no provider call) |
| 63 | TestEmergencyContactRouting::test_disabled_controls_routes_contact_to_account | A TestContactSends::test_a_contact_added_while_off_rings_the_phone; A TestPlan::test_off_routes_everything_to_the_line; P add_contact_while_off |
| 64 | TestSetTimezone::test_unsupported_timezone_raises | S TestTimezone::test_an_unsupported_zone_is_refused |
| 65 | TestSetTimezone::test_a_change_that_crosses_midnight_pushes_split_hours | S TestTimezone::test_while_on_the_hours_are_applied_in_the_new_zone; A TestHoursSends::test_a_window_crossing_midnight_once_converted_is_split; P timezone_denver_with_windows; B test_b8_eastern_then_denver_moves_the_hours |
| 66 | TestSetTimezone::test_set_timezone_updates_status | S TestTimezone::test_while_on_the_hours_are_applied_in_the_new_zone, ::test_while_off_only_the_row_changes |
| 67 | TestSetTimezone::test_get_supported_timezones_nonempty | S TestTimezone::test_supported_timezones |
| 68 | TestHoursSurviveOffAndOn::test_listed_and_emergency_callers_with_the_list_and_hours | A TestHoursSends::test_new_hours_re_route_the_filters_in_place (Grandma tc:<entry>, Doctor account:); A TestHoursSends::test_two_windows_chain_and_the_number_enters_the_weekday_one[False] (vm:101); A TestPlan::test_emergency_contacts_always_ring |
| 69 | TestHoursSurviveOffAndOn::test_unlisted_callers_get_busy_when_that_is_the_choice | A TestHoursSends::test_a_window_crossing_midnight_once_converted_is_split[BUSY] (number sys:busy); A TestHoursSends::test_removing_hours_points_filters_at_the_phone_before_the_delete[BUSY] (sys:busy after removal); A TestPlan::test_list_enforced_holds_unlisted_callers; B test_b18 |
| 70 | TestHoursSurviveOffAndOn::test_turning_off_points_contacts_at_the_phone | A TestOffAndLockSends::test_turning_off_points_filters_at_the_phone_then_deletes; A test_reconcile_off_clears_window_refs (existing); B test_b5_disable |
| 71 | TestHoursSurviveOffAndOn::test_turning_back_on_rebuilds_the_hours | S TestReenable::test_reuses_the_recorded_box_and_rebuilds_with_stored_handles (current with window ""); A TestEnableSends::test_turning_back_on_rebuilds_the_hours[False]; B test_b6_reenable_with_windows |
| 72 | TestHoursSurviveOffAndOn::test_turning_back_on_keeps_hours_when_anyone_may_call | A TestEnableSends::test_turning_back_on_rebuilds_the_hours[True] (number tc:<new entry>) |
| 73 | TestHoursSurviveOffAndOn::test_removing_hours_points_listed_callers_at_the_phone | A TestHoursSends::test_removing_hours_points_filters_at_the_phone_before_the_delete[VOICEMAIL] (vm:101, all filters account:, delete after last filter) |
| 74 | TestHoursSurviveOffAndOn::test_switching_to_anyone_never_skips_hours_it_cannot_find | A TestAdmissionSends::test_windows_whose_condition_is_unknown_are_rebuilt; P allow_all_with_an_empty_entry_ref |
| 75 | TestHoursSurviveOffAndOn::test_a_failed_switch_with_hours_changes_nothing_here | S TestAllowAllCallers::test_a_failure_changes_nothing_here; P allow_all_fails_at_routing |
| 76 | TestHoursSurviveOffAndOn::test_filters_are_changed_in_place_never_deleted | A TestOffAndLockSends::test_filters_are_never_deleted_across_off_and_on (busy → off → on → remove hours: no delCallerIDFiltering, refs unchanged) |
| 77 | TestHoursSurviveOffAndOn::test_a_failed_turn_off_keeps_filter_ids_the_carrier_has | S TestDisable::test_a_failure_keeps_controls_on_and_the_reported_handles; A TestOffAndLockSends::test_a_failed_turn_off_keeps_the_filter_refs (delTimeCondition fails → PolicyApplyError.handles keep f1/f2) |
| 78 | TestHoursSurviveOffAndOn::test_a_failed_turn_on_puts_the_number_back_on_the_phone | S TestReenable::test_a_failure_keeps_the_reported_handles_and_puts_the_number_back, ::test_an_unwrapped_failure_still_puts_the_number_back (restore = apply(enabled=False, attach line, {ADMISSION})); A TestAdmissionSends::test_an_off_line_routes_the_number_to_the_phone (that apply → account:); P reenable_fails_at_weekday_time_condition; B test_b12_reenable_* |

Dropped: none.

## New coverage with no old counterpart (service)

- Cross-operation contract (S TestWriteContract, parametrized over 11 operations): PolicyApplyError → original cause re-raised (identity, not PolicyApplyError), `e.handles` stored, orphan logged by ref + DID; success stores exactly the returned handles.
- `stores_rules=False` (S TestCallTimeProvider): no handles stored on success/failure; re-enable restore still runs. One strict xfail: `test_a_new_contact_gets_no_handle` (app issue, below).
- While-off no-call paths for after-hours / timezone / allow-all / sync; lock applies while off.
- Re-enable: requested+recorded box passed together; restore failure swallowed (original raised); restore uses the line attach_line returned (interim §3.6).
- remove_contact invalid uuid; badly formed time; get_status fields.

## App issue noticed (not changed)

`ParentalControlsService.add_contact` writes `handles.contacts.get(contact_id, "")` onto
the new row via `insert_contact` regardless of `capabilities.stores_rules`; every other
write path goes through `_store`, which honours it. Harmless while a call-time provider
answers `""`, but inconsistent with §3.9 / the brief. Pinned as a strict xfail.
