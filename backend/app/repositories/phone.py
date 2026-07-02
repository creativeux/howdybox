import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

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
