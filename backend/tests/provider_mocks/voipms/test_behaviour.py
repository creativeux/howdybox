"""The VoIP.ms mock's behaviour beyond today's tests (spec §4.1, §4.2),
always through the real client."""

from datetime import UTC, datetime, timedelta

import pytest

from app.clients.voipms import VoipMsError
from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import (
    Account,
    Inventory,
    NumberForSale,
    VoipMsWorld,
)

LINE = {
    "protocol": "1",
    "auth_type": "1",
    "password": "line-secret",
    "device_type": "2",
    "lock_international": "1",
    "international_route": "1",
    "music_on_hold": "default",
    "allowed_codecs": "ulaw;g729",
    "dtmf_mode": "auto",
    "nat": "yes",
    "canada_routing": "1",
}


@pytest.fixture
def world() -> VoipMsWorld:
    return VoipMsWorld()


async def _line(world: VoipMsWorld, name: str = "kitchen") -> tuple[str, str]:
    client = voipms_client(world)
    created = await client.create_sub_account(username=name, **LINE)
    await client.close()
    return created.id, created.account


# --- §4.1: the 8 methods today's tests never needed ---------------------------


@pytest.mark.parametrize(
    ("method", "status"),
    [
        ("get_ring_groups", "no_ringgroup"),
        ("get_ivrs", "no_ivr"),
        ("get_forwardings", "no_forwarding"),
        ("get_call_huntings", "no_callhunting"),
        ("get_queues", "no_queue"),
        ("get_disas", "no_disa"),
        ("get_sip_uris", "no_sipuri"),
    ],
)
async def test_diagnostics_listings_answer_none(world, method, status) -> None:
    result = await getattr(voipms_client(world), method)()
    assert result.status == status


async def test_advanced_balance_counts_calls(world) -> None:
    world.add_call(callerid="3035550100", destination="7205550199", seconds=90)
    world.add_call(
        callerid="3035550100",
        destination="7205550199",
        seconds=30,
        at=world.clock.now() - timedelta(days=2),
    )
    detail = (await voipms_client(world).get_balance_advanced()).balance
    assert detail.current_balance == world.operator_balance
    assert (detail.calls_total, detail.calls_today) == (2, 1)
    # VoIP.ms sends time_today as a number of seconds (recorded).
    assert (detail.time_total, detail.time_today) == ("00:02:00", "90")
    assert world.calls[-1] == ("getBalance", {"advanced": "true"})


async def test_today_is_voipms_day_in_us_eastern(world) -> None:
    """02:00 UTC on 16 July is 22:00 on the 15th in New York: a call at 20:00
    UTC on the 15th is today, one at 03:00 UTC on the 15th is not."""
    world.clock = ManualClock(datetime(2026, 7, 16, 2, tzinfo=UTC))
    for hour in (20, 3):
        world.add_call(
            callerid="3035550100",
            destination="7205550199",
            at=datetime(2026, 7, 15, hour, tzinfo=UTC),
        )
    detail = (await voipms_client(world).get_balance_advanced()).balance
    assert detail.calls_today == 1


def test_the_account_password_is_kept_out_of_repr() -> None:
    world = VoipMsWorld()
    world.account.password = "scenario-secret"
    assert "scenario-secret" not in repr(world)


# --- §4.2 ---------------------------------------------------------------------


async def test_a_new_line_is_not_registered(world) -> None:
    _, account = await _line(world)
    status = await voipms_client(world).get_registration_status(account)
    assert status.registered == "no"
    assert status.registrations == []


async def test_register_and_unregister(world) -> None:
    _, account = await _line(world)
    world.register_line(account)
    status = await voipms_client(world).get_registration_status(account)
    assert status.registered == "yes"
    assert status.registrations[0].server_name == "Denver"
    assert status.registrations[0].register_ip == "203.0.113.10"
    world.unregister_line(account)
    assert (
        await voipms_client(world).get_registration_status(account)
    ).registered == "no"


async def test_lines_register_on_their_own_after_a_while(world) -> None:
    world.auto_register_after = 3
    _, account = await _line(world)
    client = voipms_client(world)
    assert (await client.get_registration_status(account)).registered == "no"
    world.clock.advance(3)  # the world's clock, not real time
    assert (await client.get_registration_status(account)).registered == "yes"


async def test_set_sub_account_applies_the_fields_it_is_given(world) -> None:
    sub_id, account = await _line(world)
    client = voipms_client(world)
    await client.set_sub_account(id=sub_id, max_expiry="120", lock_international="0")
    [sub] = (await client.get_sub_accounts(account=account)).accounts
    assert sub.max_expiry == "120"
    assert sub.model_dump()["lock_international"] == "0"
    assert sub.device_type == "2"  # set at creation, kept
    assert sub.model_dump()["password"] == "line-secret"  # VoIP.ms reports it


async def test_set_sub_account_with_an_unknown_id(world) -> None:
    with pytest.raises(VoipMsError) as raised:
        await voipms_client(world).set_sub_account(id="999999", max_expiry="120")
    assert raised.value.status == "invalid_id"


async def test_number_search_comes_from_the_inventory(world) -> None:
    world.inventory = Inventory(
        rate_centers={"CO": ["DENVER", "BOULDER"], "ON": ["TORONTO"]},
        numbers={
            "CO/DENVER": [NumberForSale("7205550101", monthly="1.10")],
            "ON/TORONTO": [NumberForSale("4165550101")],
        },
        provinces={"ON"},
    )
    client = voipms_client(world)
    assert [s.state for s in (await client.get_states()).states] == ["CO"]
    assert [p.province for p in (await client.get_provinces()).provinces] == ["ON"]
    centers = (await client.get_rate_centers_usa("CO")).ratecenters
    assert [c.ratecenter for c in centers] == ["DENVER", "BOULDER"]
    denver = (await client.get_dids_usa("CO", ratecenter="DENVER")).dids
    assert [(d.did, d.perminute_monthly) for d in denver] == [("7205550101", "1.10")]
    assert (await client.get_dids_usa("CO", ratecenter="BOULDER")).dids == []
    toronto = (await client.get_dids_can("ON", ratecenter="TORONTO")).dids
    assert [d.did for d in toronto] == ["4165550101"]


async def test_a_bought_number_is_no_longer_for_sale(world) -> None:
    client = voipms_client(world)
    await client.order_did(
        did="7205550199",
        routing="sys:hangup",
        pop="5",
        dialtime=60,
        cnam=0,
        billing_type=1,
    )
    assert (await client.get_dids_usa("CO", ratecenter="DENVER")).dids == []


async def test_an_unknown_state_is_refused(world) -> None:
    with pytest.raises(VoipMsError) as raised:
        await voipms_client(world).get_rate_centers_usa("ZZ")
    assert raised.value.status == "invalid_state"


async def test_listing_no_numbers_is_no_did_but_a_lookup_is_invalid_did(world) -> None:
    client = voipms_client(world)
    listing = await client.get_dids_info()
    assert listing.status == "no_did"  # the client maps it to empty
    assert listing.dids == []
    with pytest.raises(VoipMsError) as raised:
        await client.get_dids_info(did="7205550100")
    assert raised.value.status == "invalid_did"


def _summer(hour: int) -> datetime:
    return datetime(2026, 7, 15, hour, tzinfo=UTC)


async def test_cdr_dates_are_on_voipms_time_base(world) -> None:
    """At timezone=0, VoIP.ms reports UTC plus the US-Eastern DST amount."""
    world.add_call(callerid="3035550100", destination="7205550199", at=_summer(13))
    world.add_call(
        callerid="3035550100",
        destination="7205550199",
        at=datetime(2026, 1, 15, 13, tzinfo=UTC),
    )
    rows = (await voipms_client(world).get_cdr("2026-01-01", "2026-12-31", 0)).cdr
    assert [r.date for r in rows] == ["2026-07-15 14:00:00", "2026-01-15 13:00:00"]


async def test_cdr_honours_the_date_range_on_that_time_base(world) -> None:
    # 23:30 UTC on 14 July is 00:30 on 15 July on VoIP.ms's summer base.
    world.add_call(
        callerid="3035550100",
        destination="7205550199",
        at=datetime(2026, 7, 14, 23, 30, tzinfo=UTC),
    )
    client = voipms_client(world)
    assert len((await client.get_cdr("2026-07-15", "2026-07-15", 0)).cdr) == 1
    assert (await client.get_cdr("2026-07-14", "2026-07-14", 0)).cdr == []


async def test_cdr_keeps_disposition_duration_and_narrative(world) -> None:
    call = world.add_call(
        callerid="3035550100",
        destination="7205550199",
        disposition="NOANSWER",
        seconds=0,
        at=_summer(13),
    )
    call.call_logs = "Time condition did not match"
    [row] = (await voipms_client(world).get_cdr("2026-07-15", "2026-07-15", 0)).cdr
    assert (row.disposition, row.seconds, row.duration) == ("NOANSWER", 0, "00:00:00")
    assert row.call_logs == "Time condition did not match"


async def test_cdr_with_bad_dates_is_refused(world) -> None:
    with pytest.raises(VoipMsError) as raised:
        await voipms_client(world).get_cdr("yesterday", "2026-07-15", 0)
    assert raised.value.status == "invalid_date"


async def test_wrong_credentials_are_refused(world) -> None:
    world.account = Account(username="operator@example.com", password="right")
    good = voipms_client(world, username="operator@example.com", password="right")
    await good.get_balance()
    bad = voipms_client(world, username="operator@example.com", password="wrong")
    with pytest.raises(VoipMsError) as raised:
        await bad.get_balance()
    assert raised.value.status == "invalid_credentials"


async def test_an_address_not_whitelisted_is_refused(world) -> None:
    world.account = Account(ip_whitelisted=False)
    with pytest.raises(VoipMsError) as raised:
        await voipms_client(world).get_balance()
    assert raised.value.status == "ip_not_enabled"


async def test_any_credentials_by_default(world) -> None:
    client = voipms_client(world, username="anyone@example.com", password="x")
    assert (await client.get_balance()).balance["current_balance"] == "999.00"


async def test_e911_validate_can_be_made_to_refuse(world) -> None:
    world.e911_refusal = "invalid_address"
    with pytest.raises(VoipMsError) as raised:
        await voipms_client(world).e911_validate("7205550199", street_name="Main St")
    assert raised.value.status == "invalid_address"


# --- WS8b P1: behaviour the parity harness relies on (spec §8.1) -------------


async def test_a_second_filter_for_the_same_number_and_did_is_used_filter(
    world,
) -> None:
    client = voipms_client(world)
    await client.set_caller_id_filtering("5550001111", "3035550100", "account:a")
    with pytest.raises(VoipMsError) as exc:
        await client.set_caller_id_filtering("5550001111", "3035550100", "vm:1")
    # Another number, or the same number on another DID, is a new filter.
    await client.set_caller_id_filtering("5550002222", "3035550100", "account:a")
    await client.set_caller_id_filtering("5550001111", "3035550199", "account:a")
    await client.close()
    assert exc.value.status == "used_filter"
    assert len(world.filters) == 3


async def test_an_in_place_filter_update_changes_only_the_routing(world) -> None:
    client = voipms_client(world)
    created = await client.set_caller_id_filtering(
        "5550001111", "3035550100", "account:a", note="Grandma"
    )
    fid = str(created.filtering)
    await client.set_caller_id_filtering(
        "5559999999", "3035550199", "tc:42", note="Other", filtering=fid
    )
    await client.close()
    (only,) = world.filters
    assert (only.filtering, only.callerid, only.did, only.note) == (
        fid,
        "5550001111",
        "3035550100",
        "Grandma",
    )
    assert only.routing == "tc:42"


async def test_deleting_an_unknown_time_condition_succeeds(world) -> None:
    client = voipms_client(world)
    await client.del_time_condition("no-such-tc")
    await client.close()
    assert world.time_conditions == []


async def test_set_sub_account_keeps_the_international_lock(world) -> None:
    sub_id, _ = await _line(world)
    client = voipms_client(world)
    await client.set_sub_account(id=sub_id, lock_international="0")
    await client.close()
    (sub,) = world.sub_accounts
    assert sub.settings["lock_international"] == "0"
