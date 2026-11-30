"""VoIP.ms line-directory repository — provider-scoped translator.

Owns the VoIP.ms client for listing the account's DIDs and voicemail boxes, and
converts those provider responses into HowdyBox selection options. Implements
``LineDirectoryRepository``.

Scoped (WS6, shared tenancy):

- numbers come from ``getDIDsInfo client=<client_id>`` — the household's own
  DIDs only. WS1's line adoption creates ``phone`` rows for every unclaimed
  DID this listing returns, so it must never list another household's;
- voicemail boxes are limited to the mailboxes the household owns: those
  recorded for the account plus those its own DIDs route to (``vm:<box>``).
  A mailbox created through the API cannot be given a client owner, so the
  provider's ``client`` filter alone would hide the household's own boxes;
  the unfiltered list is never returned.

Unscoped (dedicated tenancy): the whole provider account is the household's,
except numbers assigned to a reseller client (``reseller_account`` set). Those
belong to whoever that client is, so they are left out of the listing and are
never adopted.
"""

from typing import NoReturn

from app.models.parental_controls import DIDOption, ProviderLine, VoicemailOption
from app.repositories.protocols import (
    LineDirectoryRepository,
    ProviderLookupError,
)
from app.repositories.voipms.errors import (
    classify_scoped_error,
    describe_provider_error,
)
from app.repositories.voipms.models.diagnostics import (
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsVoicemail,
)
from app.repositories.voipms.routing import extract_sub_account_from_routing
from app.repositories.voipms.scope import VoipMsAccess


def _assigned_to_client(did: VoipMsDIDInfo) -> bool:
    """True when the number is assigned to a reseller client's sub-account."""
    return did.reseller_account.strip() not in ("", "0")


class VoipMsLineDirectoryRepository(LineDirectoryRepository):
    """Implements ``LineDirectoryRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def _dids_info(self) -> VoipMsDIDsInfoResponse:
        try:
            client_id = self._access.client_id
            if client_id is None:
                resp = await self._client.get_dids_info()
                return resp.model_copy(
                    update={
                        "dids": [d for d in resp.dids if not _assigned_to_client(d)]
                    }
                )
            return await self._client.get_dids_info(client=client_id)
        except Exception as exc:
            _translate(exc)

    async def list_dids(self) -> list[DIDOption]:
        resp = await self._dids_info()
        return [DIDOption(did=d.did, description=d.description) for d in resp.dids]

    async def list_lines(self) -> list[ProviderLine]:
        resp = await self._dids_info()
        return [
            ProviderLine(
                did=d.did,
                description=d.description,
                sub_account=extract_sub_account_from_routing(d.routing or "") or "",
            )
            for d in resp.dids
        ]

    async def list_voicemails(self) -> list[VoicemailOption]:
        try:
            resp = await self._client.get_voicemails()
            boxes = resp.voicemails
            if self._access.scope is not None:
                boxes = await owned_voicemails(self._access, boxes)
        except Exception as exc:
            _translate(exc)
        return [VoicemailOption(mailbox=v.mailbox, name=v.name) for v in boxes]


async def owned_voicemails(
    access: VoipMsAccess, boxes: list[VoipMsVoicemail]
) -> list[VoipMsVoicemail]:
    """Keep the mailboxes this household owns (scoped access only).

    Owned = recorded for the account in HowdyBox, or the ``vm:`` target of a
    DID in the household's scoped number listing. Provider failures
    propagate (translated by the caller).
    """
    owned = set(access.owned.voicemails())
    client_id = access.client_id
    if client_id is not None:
        dids = await access.client.get_dids_info(client=client_id)
        for d in dids.dids:
            for routing in (
                d.routing,
                d.failover_busy,
                d.failover_unreachable,
                d.failover_noanswer,
            ):
                if routing.startswith("vm:"):
                    owned.add(routing.removeprefix("vm:"))
    return [v for v in boxes if v.mailbox in owned]


def _translate(exc: BaseException) -> NoReturn:
    kind = classify_scoped_error(exc)
    if kind is not None:
        raise ProviderLookupError(kind, describe_provider_error(exc)) from exc
    raise exc
