"""VoIP.ms parental-controls provider repository.

Owns the VoIP.ms client for parental-controls provisioning: DID routing, time
conditions, CallerID filtering, sub-account lock-international, and voicemail.
Each command is a thin wrapper over the client that translates provider failures
to ``ProviderLookupError``. Orchestration, routing-string construction, and
timezone conversion live in the service (see the Wave 3a spec).

Distinct from the DB-backed ``repositories/parental_controls.py`` — this speaks
only to the provider.
"""

import logging
import re
from typing import NoReturn

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.diagnostics import VoipMsCallerIDFilter
from app.models.parental_controls import VoicemailOption
from app.repositories.protocols import (
    ParentalControlsProviderRepository,
    ProviderLookupError,
    SubAccountConfig,
    classify_provider_error,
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


class VoipMsParentalControlsRepository(ParentalControlsProviderRepository):
    """Implements ``ParentalControlsProviderRepository`` against VoIP.ms."""

    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    async def close(self) -> None:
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
            if sub_resp.accounts:
                return account_username, sub_resp.accounts[0].model_dump()

        # Fallback: match by callerid_number across all sub-accounts.
        try:
            all_subs = await self._client.get_sub_accounts()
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
        if not sub_resp.accounts:
            raise ValueError(f"Sub-account {account} not found")
        return sub_resp.accounts[0].model_dump()

    async def apply_did_routing(self, did: str, routing: str) -> None:
        try:
            await self._client.set_did_routing(did=did, routing=routing)
        except Exception as exc:
            _translate(exc)

    async def set_lock_international(
        self, config: SubAccountConfig, lock: bool
    ) -> None:
        params = {k: str(v) for k, v in config.items() if k not in _EXCLUDED_SUB_FIELDS}
        params["lock_international"] = "1" if lock else "0"
        try:
            await self._client.set_sub_account(**params)
        except Exception as exc:
            _translate(exc)

    async def list_voicemails(self) -> list[VoicemailOption]:
        try:
            resp = await self._client.get_voicemails()
        except Exception as exc:
            _translate(exc)
        return [
            VoicemailOption(mailbox=v.mailbox, name=v.name) for v in resp.voicemails
        ]

    async def create_voicemail(self, digits: str, name: str, password: str) -> None:
        try:
            await self._client.create_voicemail(
                digits=digits, name=name, password=password
            )
        except Exception as exc:
            _translate(exc)

    async def set_caller_id_filter(
        self, *, callerid: str, did: str, routing: str, note: str
    ) -> str:
        try:
            result = await self._client.set_caller_id_filtering(
                callerid=callerid, did=did, routing=routing, note=note
            )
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
        except Exception as exc:
            _translate(exc)
        return result.filtering

    async def _existing_filter(
        self, callerid: str, did: str
    ) -> VoipMsCallerIDFilter | None:
        """The already-configured CallerID filter for ``callerid`` on ``did``, or
        ``None`` if it can't be found. A lookup failure returns ``None`` so the
        caller surfaces the original ``used_filter`` error rather than a new
        one."""
        try:
            resp = await self._client.get_caller_id_filtering(did=did)
        except Exception:
            logger.warning(
                "Could not list CallerID filters to reconcile used_filter",
                exc_info=True,
            )
            return None
        for f in resp.filtering:
            if _match_key(f.callerid) == _match_key(callerid) and _match_key(
                f.did
            ) == _match_key(did):
                return f
        return None

    async def delete_caller_id_filter(self, filtering_id: str) -> None:
        try:
            await self._client.del_caller_id_filtering(filtering_id)
        except Exception as exc:
            _translate(exc)

    async def create_time_condition(
        self,
        *,
        name: str,
        routing_match: str,
        routing_nomatch: str,
        starthour: str,
        startminute: str,
        endhour: str,
        endminute: str,
        weekdaystart: str,
        weekdayend: str,
    ) -> str:
        try:
            result = await self._client.set_time_condition(
                name=name,
                routing_match=routing_match,
                routing_nomatch=routing_nomatch,
                starthour=starthour,
                startminute=startminute,
                endhour=endhour,
                endminute=endminute,
                weekdaystart=weekdaystart,
                weekdayend=weekdayend,
            )
        except Exception as exc:
            _translate(exc)
        return result.timecondition

    async def delete_time_condition(self, tc_id: str) -> None:
        # The client already treats an already-deleted TC as success.
        try:
            await self._client.del_time_condition(tc_id)
        except Exception as exc:
            _translate(exc)


def _translate(exc: BaseException) -> NoReturn:
    kind = classify_provider_error(exc)
    if kind is not None:
        raise ProviderLookupError(kind) from exc
    raise exc
