"""Store a provider connection set up outside the wizard (extension seam S5).

The wizard's BYO connect step is the only core path that writes a
``provider_account`` row for itself. An extension that provisions provider
access by its own means stores the household's row here, inside its own
transaction, then calls ``WizardService.complete_account_connection``.

The service is provider-neutral: the credential payload is an opaque string,
encrypted as is. It imports the provider *registry* (to reject an unknown
slug) — deliberately; the registry is provider-neutral and the architecture
test allows it — but nothing provider-specific.
"""

import logging
import uuid

from cryptography.fernet import InvalidToken
from sqlmodel import Session

from app.encryption import decrypt, encrypt
from app.models.account import HouseholdNotFoundError
from app.models.provider import ProviderAccount, ProviderConnectionConflictError
from app.providers.registry import get_adapter
from app.repositories.account import AccountRepository
from app.repositories.provider_account import ProviderAccountRepository

logger = logging.getLogger(__name__)


class ProviderConnectionService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._account_repo = AccountRepository(session)
        self._provider_account_repo = ProviderAccountRepository(session)

    def store_external_connection(
        self,
        account_id: uuid.UUID,
        provider: str,
        credential_payload: str,
        *,
        provider_native_id: str = "",
    ) -> uuid.UUID:
        """Encrypt and store a provider_account row for a household whose
        provider access was set up outside the wizard. Flushes; the caller
        commits. Idempotent: if exactly one row exists for (account_id,
        provider), its decrypted payload equals credential_payload byte for
        byte and its provider_native_id is equal, return its id and write
        nothing. Any other existing row(s) for the pair raise
        ProviderConnectionConflictError; nothing is overwritten.

        Concurrency: the household row is locked (``SELECT ... FOR UPDATE``)
        before the read, so concurrent calls for one household serialise.

        Take ``account_id`` from your own authorised context (the household
        you just created, or the authenticated member's household), never from
        request input.

        Raises, in order and before any write:
        ``ProviderAccessUnavailableError`` (no adapter for ``provider``),
        ``HouseholdNotFoundError``, ``ProviderConnectionConflictError``.
        """
        get_adapter(provider)

        # Lock the household row before reading its connections: concurrent
        # calls for the same household serialise here, so two equal calls
        # cannot both see "no row" and insert twice (no unique constraint on
        # (account_id, provider)). Held until the caller's transaction ends.
        if self._account_repo.get_account(account_id, for_update=True) is None:
            raise HouseholdNotFoundError(account_id)

        existing = self._provider_account_repo.list_for_account(account_id, provider)
        if not existing:
            row = self._provider_account_repo.create(
                account_id,
                provider,
                encrypted_credentials=encrypt(credential_payload),
                provider_native_id=provider_native_id,
            )
            logger.info(
                "Stored external %s connection %s for household %s",
                provider,
                row.id,
                account_id,
            )
            return row.id

        if len(existing) == 1 and _is_equal(
            existing[0], credential_payload, provider_native_id
        ):
            return existing[0].id

        logger.warning(
            "Refused external %s connection for household %s: %d different "
            "row(s) already stored",
            provider,
            account_id,
            len(existing),
        )
        raise ProviderConnectionConflictError(account_id, provider)


def _is_equal(
    row: ProviderAccount, credential_payload: str, provider_native_id: str
) -> bool:
    """Byte-exact payload and native-id equality; an undecryptable row is
    never equal."""
    if row.provider_native_id != provider_native_id:
        return False
    try:
        stored = decrypt(row.encrypted_credentials)
    except (InvalidToken, ValueError, UnicodeDecodeError):
        return False
    return stored == credential_payload
