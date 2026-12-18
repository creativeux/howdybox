"""VoIP.ms call-policy commands (WS8b §10).

The single provider calls the call-policy adapter
(``voipms/call_policy.py``) is built from: DID routing, time conditions,
CallerID filtering, sub-account lock-international, and voicemail. Each
command is a thin wrapper over the client that translates provider failures
to ``ProviderLookupError``. Ordering, routing strings (``plan``) and handle
bookkeeping live in the adapter; reference-clock conversion in
``voipms/reference_clock.py``.

Distinct from the DB-backed ``repositories/parental_controls.py`` — this speaks
only to the provider.

WS6 (shared tenancy): the sub-account fallback scan lists only the
household's sub-accounts (``getSubAccounts account=<client_id>``); the
voicemail listing is limited to the household's own mailboxes; and mailbox
numbers are a fleet-wide namespace, so ``create_voicemail`` picks another
number when the provider says one is taken (both tenancies). Every other call
here is keyed by an identifier WS1 has already own-checked.
"""

import logging
import re
import secrets
from collections.abc import Sequence
from typing import NoReturn

from app.clients.voipms import VoipMsError
from app.models.parental_controls import VoicemailOption
from app.repositories.protocols import (
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
)
from app.repositories.voipms.errors import (
    classify_scoped_error,
    describe_provider_error,
)
from app.repositories.voipms.line_directory import owned_voicemails
from app.repositories.voipms.models.diagnostics import (
    VoipMsCallerIDFilter,
    VoipMsTimeCondition,
)
from app.repositories.voipms.reference_clock import WeeklyRange
from app.repositories.voipms.scope import VoipMsAccess, refresh_billing_date
from app.repositories.voipms.time_conditions import encode_ranges, same_field_value
from app.repositories.voipms.write_reliability import (
    create_confirmed,
    require_snapshot,
    retry_once_if_indeterminate,
    snapshot_ids,
)

logger = logging.getLogger(__name__)

# Sub-account fields that setSubAccount does not accept (read-only identity).
_EXCLUDED_SUB_FIELDS: frozenset[str] = frozenset({"account", "username"})


def _match_key(value: str) -> str:
    """Trailing significant digits of a phone/DID value, so a stored filter
    matches regardless of formatting or a leading country code (e.g.
    ``13035550199`` and ``3035550199`` compare equal)."""
    digits = re.sub(r"\D", "", value)
    return digits[-10:] if len(digits) >= 10 else digits


# VoIP.ms truncates time-condition names to this many characters.
_TC_NAME_MAX_LEN = 15


def _tc_matches(tc: VoipMsTimeCondition, wanted: dict[str, str]) -> bool:
    """Whether ``tc`` is the time condition a create with ``wanted`` makes.

    Matched on name *and* every value sent, so a stale same-named condition
    (e.g. left by another environment sharing the account) is never adopted
    in place of one whose create did not apply. Multi-range hour fields
    (``"19;00"``) are compared element by element, in order.
    """
    name = wanted["name"]
    if tc.name not in (name, name[:_TC_NAME_MAX_LEN]):
        return False
    return all(
        same_field_value(getattr(tc, field), value)
        for field, value in wanted.items()
        if field != "name"
    )


# Mailbox allocation: attempts before giving up on a taken number.
_MAILBOX_ATTEMPTS = 3


def _mailbox_taken(exc: VoipMsError) -> bool:
    """Whether a createVoicemail rejection means "that number is in use".

    The API reference documents no createVoicemail-specific status; VoIP.ms
    reports duplicates with ``used_*`` statuses (``used_number`` etc.), so any
    of those is treated as taken. Unverified live — see the WS6 README.
    """
    return exc.status.startswith("used_")


# A line's VoIP.ms sub-account settings, read to re-send them with the
# international lock changed (setSubAccount replaces every field).
SubAccountConfig = dict[str, str]


def _random_mailbox() -> str:
    return str(1000 + secrets.randbelow(9000))


class VoipMsPolicyCommands:
    """The VoIP.ms commands behind ``VoipMsCallPolicyRepository``, the only
    thing that uses them (WS8b §10). Not a public contract."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def resolve_sub_account(self, did: str) -> tuple[str, SubAccountConfig]:
        try:
            dids_resp = await self._client.get_dids_info(did=did)
        except Exception as exc:
            _translate(exc)
        if not dids_resp.dids:
            raise ValueError(f"DID {did} not found in VoIP.ms account")

        routing = dids_resp.dids[0].routing

        # Fast path: routing already points to a sub-account.
        if routing.startswith("account:"):
            account_username = routing.removeprefix("account:")
            try:
                sub_resp = await self._client.get_sub_accounts(account=account_username)
            except Exception as exc:
                _translate(exc)
            # Only the exact line the DID routes to (as get_sub_account_config).
            if sub_resp.accounts and sub_resp.accounts[0].account == account_username:
                return account_username, sub_resp.accounts[0].model_dump()

        # Fallback: match by callerid_number across the account's
        # sub-accounts (scoped: only the household's reseller client's).
        try:
            client_id = self._access.client_id
            all_subs = (
                await self._client.get_sub_accounts()
                if client_id is None
                else await self._client.get_sub_accounts(account=client_id)
            )
        except Exception as exc:
            _translate(exc)
        for sub in all_subs.accounts:
            if sub.callerid_number == did:
                return sub.account, sub.model_dump()

        raise ValueError(f"No sub-account found for DID {did}")

    async def get_sub_account_config(self, account: str) -> SubAccountConfig:
        try:
            sub_resp = await self._client.get_sub_accounts(account=account)
        except Exception as exc:
            _translate(exc)
        # Only the exact line asked for (see the remediation repository).
        if not sub_resp.accounts or sub_resp.accounts[0].account != account:
            raise ValueError(f"Sub-account {account} not found")
        return sub_resp.accounts[0].model_dump()

    async def apply_did_routing(self, did: str, routing: str) -> None:
        try:
            await retry_once_if_indeterminate(
                "setDIDRouting",
                lambda: self._client.set_did_routing(did=did, routing=routing),
            )
        except Exception as exc:
            _translate(exc)

    async def set_lock_international(
        self, config: SubAccountConfig, lock: bool
    ) -> None:
        params = {k: str(v) for k, v in config.items() if k not in _EXCLUDED_SUB_FIELDS}
        params["lock_international"] = "1" if lock else "0"
        params = refresh_billing_date(params)
        try:
            await retry_once_if_indeterminate(
                "setSubAccount", lambda: self._client.set_sub_account(**params)
            )
        except Exception as exc:
            _translate(exc)

    async def list_voicemails(self) -> list[VoicemailOption]:
        try:
            resp = await self._client.get_voicemails()
            boxes = resp.voicemails
            if self._access.scope is not None:
                boxes = await owned_voicemails(self._access, boxes)
        except Exception as exc:
            _translate(exc)
        return [VoicemailOption(mailbox=v.mailbox, name=v.name) for v in boxes]

    async def create_voicemail(self, digits: str, name: str, password: str) -> str:
        # Mailbox numbers are unique across the whole provider account, which
        # under shared tenancy holds every household's boxes: on "taken",
        # pick another number (same pattern as sub-account usernames).
        for attempt in range(_MAILBOX_ATTEMPTS):
            try:
                await self._client.create_voicemail(
                    digits=digits, name=name, password=password
                )
                return digits
            except VoipMsError as exc:
                if _mailbox_taken(exc) and attempt < _MAILBOX_ATTEMPTS - 1:
                    digits = _random_mailbox()
                    logger.info("Voicemail number taken; trying another")
                    continue
                _translate(exc)
            except Exception as exc:
                _translate(exc)
        raise AssertionError("unreachable")  # pragma: no cover

    async def set_caller_id_filter(
        self, *, callerid: str, did: str, routing: str, note: str
    ) -> str:
        # A filter for this caller on this DID may already exist (another
        # environment sharing the account, or a partially-failed add): only one
        # that is new since before the create can be ours. A pre-existing match
        # is never adopted on an indeterminate outcome; the create is retried
        # once instead, and the provider's definite ``used_filter`` answer takes
        # the non-destructive reuse path below.
        before = await snapshot_ids(
            "setCallerIDFiltering", lambda: self._filter_ids(did)
        )

        async def create() -> str:
            result = await self._client.set_caller_id_filtering(
                callerid=callerid, did=did, routing=routing, note=note
            )
            return result.filtering

        async def read_back() -> str | None:
            existing = require_snapshot(before)
            matches = [
                f.filtering
                for f in await self._matching_filters(callerid, did)
                if f.filtering not in existing
            ]
            if len(matches) > 1:
                # Ambiguous: never adopt on a guess.
                raise ProviderWriteUnconfirmedError()
            return matches[0] if matches else None

        try:
            return await create_confirmed("setCallerIDFiltering", create, read_back)
        except VoipMsError as exc:
            # ``used_filter`` means VoIP.ms already has a CallerID filter for this
            # number on this DID — e.g. created in another environment that
            # shares this VoIP.ms account, or left behind by a partially-failed
            # add. Reuse the existing filter's id so the add is idempotent. We
            # deliberately do NOT modify the existing filter: its id may be
            # referenced by that other environment on the shared account.
            if exc.status == "used_filter":
                existing = await self._existing_filter(callerid, did)
                if existing is not None:
                    if existing.routing != routing:
                        # Reuse is non-destructive, so the effective routing is
                        # the existing filter's, not the one just requested. Flag
                        # the divergence (id + DID only; routing targets can name
                        # sub-accounts).
                        logger.warning(
                            "Reusing existing CallerID filter %s on DID %s whose "
                            "routing differs from the requested routing; the "
                            "existing routing is kept",
                            existing.filtering,
                            did,
                        )
                    return existing.filtering
            _translate(exc)
        except ProviderWriteUnconfirmedError:
            raise
        except Exception as exc:
            _translate(exc)

    async def _existing_filter(
        self, callerid: str, did: str
    ) -> VoipMsCallerIDFilter | None:
        """The already-configured CallerID filter for ``callerid`` on ``did``, or
        ``None`` if it can't be found. A lookup failure returns ``None`` so the
        caller surfaces the original ``used_filter`` error rather than a new
        one."""
        try:
            return await self._find_filter(callerid, did)
        except Exception:
            logger.warning(
                "Could not list CallerID filters to reconcile used_filter",
                exc_info=True,
            )
            return None

    async def _find_filter(
        self, callerid: str, did: str
    ) -> VoipMsCallerIDFilter | None:
        """The CallerID filter for ``callerid`` on ``did`` (``None`` if absent).
        A lookup failure propagates."""
        matches = await self._matching_filters(callerid, did)
        return matches[0] if matches else None

    async def _matching_filters(
        self, callerid: str, did: str
    ) -> list[VoipMsCallerIDFilter]:
        """Every CallerID filter for ``callerid`` on ``did``. A lookup failure
        propagates."""
        resp = await self._client.get_caller_id_filtering(did=did)
        return [
            f
            for f in resp.filtering
            if _match_key(f.callerid) == _match_key(callerid)
            and _match_key(f.did) == _match_key(did)
        ]

    async def _filter_ids(self, did: str) -> set[str]:
        """Ids of the CallerID filters on ``did`` (pre-create snapshot)."""
        resp = await self._client.get_caller_id_filtering(did=did)
        return {f.filtering for f in resp.filtering if f.filtering}

    async def filter_ids(self, did: str) -> set[str]:
        """Ids of the CallerID filters on ``did``. A provider failure is
        translated (the read after a failed delete, WS8b D16)."""
        try:
            return await self._filter_ids(did)
        except Exception as exc:
            _translate(exc)

    async def route_caller_id_filter(
        self, *, filtering_id: str, callerid: str, did: str, routing: str, note: str
    ) -> str:
        try:
            # Setting the same routing twice is harmless, so an indeterminate
            # outcome is simply tried again.
            result = await retry_once_if_indeterminate(
                "setCallerIDFiltering",
                lambda: self._client.set_caller_id_filtering(
                    callerid=callerid,
                    did=did,
                    routing=routing,
                    note=note,
                    filtering=filtering_id,
                ),
            )
            return result.filtering or filtering_id
        except VoipMsError as exc:
            if exc.status != "invalid_filter":
                _translate(exc)
        except Exception as exc:
            _translate(exc)
        # The provider no longer has that filter (removed outside this app):
        # nothing was changed, so make a new one.
        return await self.set_caller_id_filter(
            callerid=callerid, did=did, routing=routing, note=note
        )

    async def delete_caller_id_filter(self, filtering_id: str) -> None:
        try:
            await retry_once_if_indeterminate(
                "delCallerIDFiltering",
                lambda: self._client.del_caller_id_filtering(filtering_id),
            )
        except Exception as exc:
            _translate(exc)

    async def create_time_condition(
        self,
        *,
        name: str,
        routing_match: str,
        routing_nomatch: str,
        ranges: Sequence[WeeklyRange],
    ) -> str:
        wanted = {
            "name": name,
            "routing_match": routing_match,
            "routing_nomatch": routing_nomatch,
            **encode_ranges(ranges),
        }

        # An identical time condition may already exist (left by another
        # environment sharing the account, which may delete it later): only
        # one that is new since before the create can be ours.
        before = await snapshot_ids("setTimeCondition", self._time_condition_ids)

        async def create() -> str:
            result = await self._client.set_time_condition(**wanted)
            return result.timecondition

        async def read_back() -> str | None:
            existing = require_snapshot(before)
            resp = await self._client.get_time_conditions()
            matches = [
                tc
                for tc in resp.timeconditions
                if tc.timecondition not in existing and _tc_matches(tc, wanted)
            ]
            if len(matches) > 1:
                # Ambiguous: never adopt on a guess.
                raise ProviderWriteUnconfirmedError()
            return matches[0].timecondition if matches else None

        try:
            return await create_confirmed("setTimeCondition", create, read_back)
        except ProviderWriteUnconfirmedError:
            raise
        except Exception as exc:
            _translate(exc)

    async def _time_condition_ids(self) -> set[str]:
        resp = await self._client.get_time_conditions()
        return {tc.timecondition for tc in resp.timeconditions if tc.timecondition}

    async def delete_time_condition(self, tc_id: str) -> None:
        # The client already treats an already-deleted TC as success.
        try:
            await retry_once_if_indeterminate(
                "delTimeCondition", lambda: self._client.del_time_condition(tc_id)
            )
        except Exception as exc:
            _translate(exc)


def _translate(exc: BaseException) -> NoReturn:
    kind = classify_scoped_error(exc)
    if kind is not None:
        raise ProviderLookupError(kind, describe_provider_error(exc)) from exc
    raise exc
