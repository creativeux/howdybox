import uuid
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from app.models.wizard import BillingType, Phone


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

    def get_by_did(self, did: str, account_id: uuid.UUID) -> Phone | None:
        stmt = select(Phone).where(Phone.did == did, Phone.account_id == account_id)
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
        phone = Phone(
            account_id=account_id,
            provider_account_id=provider_account_id,
            did=did,
            sub_account_name=sub_account_name,
            billing_type=None,
        )
        self._session.add(phone)
        self._session.flush()
        return phone

    def create(
        self,
        account_id: uuid.UUID,
        did: str,
        billing_type: BillingType,
        friendly_name: str = "",
        provider_account_id: uuid.UUID | None = None,
    ) -> Phone:
        phone = Phone(
            account_id=account_id,
            provider_account_id=provider_account_id,
            did=did,
            billing_type=billing_type,
            friendly_name=friendly_name,
        )
        self._session.add(phone)
        self._session.flush()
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
