"""HowdyBox line-directory service.

Lists the account's lines (DIDs) and voicemail boxes for selection UIs. Depends
on ``LineDirectoryRepository`` for the provider listing — no provider knowledge.

When given an ownership context (``session`` + ``account_id``) the DID listing
also reconciles with ``phone`` ownership (WS1):

- a listed DID with no ``phone`` row in any account is **adopted** — a
  ``phone`` row is created for this account, so the per-line endpoints (which
  hard-fail on unowned DIDs) work for numbers bought outside the wizard;
- a listed DID that another account owns is neither adopted nor listed.

Adoption runs on a GET, so two requests can race to adopt the same DID.
``phone.did`` is unique; the losing insert rolls back to its savepoint and the
row the winner wrote decides (same account → listed; another → skipped).

Adoption is sound only because the listing comes from the account's **own**
provider credentials. Under shared provider tenancy WS6 must keep that true
(listing scoped to the household's provider client).
"""

import logging
import uuid

from sqlmodel import Session

from app.models.parental_controls import DIDOption, ProviderLine, VoicemailOption
from app.repositories.phone import DidAlreadyRecordedError, PhoneRepository
from app.repositories.protocols import LineDirectoryRepository
from app.services.phones import phone_option

logger = logging.getLogger(__name__)


class LineDirectoryService:
    def __init__(
        self,
        repo: LineDirectoryRepository,
        session: Session | None = None,
        account_id: uuid.UUID | None = None,
        provider_account_id: uuid.UUID | None = None,
    ) -> None:
        if session is not None and account_id is None:
            msg = "account_id is required when a session is provided"
            raise ValueError(msg)
        self._repo = repo
        self._session = session
        self._account_id = account_id
        self._provider_account_id = provider_account_id

    async def close(self) -> None:
        await self._repo.close()

    async def list_dids(self) -> list[DIDOption]:
        if self._session is None or self._account_id is None:
            # Provider listing only, no ownership reconciliation.
            return await self._repo.list_dids()
        return await self._list_owned_dids(self._session, self._account_id)

    async def _list_owned_dids(
        self, session: Session, account_id: uuid.UUID
    ) -> list[DIDOption]:
        lines = await self._repo.list_lines()
        phones = PhoneRepository(session)
        owners = phones.owners_by_did([line.did for line in lines])

        listed: list[ProviderLine] = []
        adopted = False
        for line in lines:
            line_owners = owners.get(line.did, set())
            if line_owners and account_id not in line_owners:
                logger.debug("Skipping DID owned by another account: %s", line.did)
                continue
            if not line_owners:
                try:
                    phones.create_adopted(
                        account_id,
                        line.did,
                        self._provider_account_id,
                        sub_account_name=line.sub_account,
                    )
                    adopted = True
                except DidAlreadyRecordedError as exc:
                    # A concurrent request recorded the DID first: ours if it
                    # was this account, otherwise the ownership rule applies.
                    owners[line.did] = {exc.owner}
                    if exc.owner != account_id:
                        logger.debug(
                            "Skipping DID owned by another account: %s", line.did
                        )
                        continue
                owners[line.did] = {account_id}  # duplicate DIDs in one listing
            listed.append(line)
        if adopted:
            session.commit()
        # The household's own record of each phone carries its name and state.
        rows = {phone.did: phone for phone in phones.get_by_account(account_id)}
        return [
            phone_option(rows[line.did], line.description)
            if line.did in rows
            else DIDOption(did=line.did, description=line.description)
            for line in listed
        ]

    async def list_voicemails(self) -> list[VoicemailOption]:
        return await self._repo.list_voicemails()
