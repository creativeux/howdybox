import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models.wizard import BillingType, Phone


class DidAlreadyRecordedError(Exception):
    """A ``phone`` row for this DID already exists (``phone.did`` is unique).

    ``owner`` is the account that holds it — possibly the caller's own (a
    concurrent request recorded it first). Carries no row data.
    """

    def __init__(self, owner: uuid.UUID) -> None:
        super().__init__("A phone row for this DID already exists")
        self.owner = owner


class PhoneRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_id(self, phone_id: uuid.UUID) -> Phone | None:
        stmt = select(Phone).where(Phone.id == phone_id)
        return self._session.exec(stmt).first()

    def get_by_account(self, account_id: uuid.UUID) -> list[Phone]:
        stmt = (
            select(Phone)
            .where(Phone.account_id == account_id)
            .order_by(Phone.created_at)
        )
        return list(self._session.exec(stmt).all())

    def get_by_did(
        self, did: str, account_id: uuid.UUID, *, for_update: bool = False
    ) -> Phone | None:
        """The household's phone with this number. ``for_update`` locks the
        row until the transaction ends, serialising writers for the same
        phone. SQLite ignores the lock."""
        stmt = select(Phone).where(Phone.did == did, Phone.account_id == account_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self._session.exec(stmt).first()

    def get_by_sub_account(
        self, sub_account: str, account_id: uuid.UUID
    ) -> Phone | None:
        """Owned phone whose provider sub-account **name** is ``sub_account``.

        Only the line name is accepted, never the numeric sub-account id: the
        provider reads a numeric ``getSubAccounts account=`` as a reseller
        client id, which under shared tenancy names a whole household."""
        if not sub_account:
            return None
        stmt = select(Phone).where(
            Phone.account_id == account_id,
            Phone.sub_account_name == sub_account,
        )
        return self._session.exec(stmt).first()

    def owners_by_did(self, dids: list[str]) -> dict[str, set[uuid.UUID]]:
        """Owning account ids per DID across **all** accounts.

        Cross-tenant by design: used only to decide whether a DID listed by
        an account's own provider credentials is unclaimed. Never returns rows.
        """
        if not dids:
            return {}
        stmt = select(Phone.did, Phone.account_id).where(col(Phone.did).in_(dids))
        owners: dict[str, set[uuid.UUID]] = {}
        for did, account_id in self._session.exec(stmt).all():
            owners.setdefault(did, set()).add(account_id)
        return owners

    def create_adopted(
        self,
        account_id: uuid.UUID,
        did: str,
        provider_account_id: uuid.UUID | None,
        sub_account_name: str = "",
    ) -> Phone:
        """Record a line found on the account's own provider account that no
        wizard created. ``billing_type`` is unknown, so it stays NULL (the same
        shape as the WS1 migration's legacy backfill)."""
        return self._insert(
            Phone(
                account_id=account_id,
                provider_account_id=provider_account_id,
                did=did,
                sub_account_name=sub_account_name,
                billing_type=None,
            )
        )

    def create(
        self,
        account_id: uuid.UUID,
        did: str,
        billing_type: BillingType,
        friendly_name: str = "",
        provider_account_id: uuid.UUID | None = None,
    ) -> Phone:
        return self._insert(
            Phone(
                account_id=account_id,
                provider_account_id=provider_account_id,
                did=did,
                billing_type=billing_type,
                friendly_name=friendly_name,
            )
        )

    def _insert(self, phone: Phone) -> Phone:
        """Insert inside a savepoint so a lost race on the unique ``did`` rolls
        back only this insert, never the caller's transaction.

        Raises ``DidAlreadyRecordedError`` (naming the holding account) when a
        row for the DID already exists.
        """
        try:
            with self._session.begin_nested():
                self._session.add(phone)
                self._session.flush()
        except IntegrityError as exc:
            owner = self._session.exec(
                select(Phone.account_id).where(Phone.did == phone.did)
            ).first()
            if owner is None:
                raise  # not the DID constraint
            raise DidAlreadyRecordedError(owner) from exc
        return phone

    def update(self, phone_id: uuid.UUID, **kwargs: object) -> Phone:
        phone = self.get_by_id(phone_id)
        if phone is None:
            msg = f"No phone with id {phone_id}"
            raise ValueError(msg)
        for key, value in kwargs.items():
            setattr(phone, key, value)
        phone.updated_at = datetime.now(UTC)
        self._session.add(phone)
        self._session.flush()
        return phone
