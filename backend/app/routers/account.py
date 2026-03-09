import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.models.account import (
    AlreadyMemberError,
    IncomingInvitationItem,
    InvitationAlreadyPendingError,
    InvitationListItem,
    InvitationNotFoundError,
    InvitedByUser,
    InviteRequest,
    InviteResponse,
    LastMemberError,
    MemberNotFoundError,
    MemberResponse,
    TooManyInvitationsError,
)
from app.repositories.user import UserRepository
from app.services.account_service import AccountService

router = APIRouter(prefix="/api/account", tags=["account"])


@router.post(
    "/invitations",
    response_model=InviteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    body: InviteRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> InviteResponse:
    svc = AccountService(session)
    try:
        svc.invite_member(account_id, user_id, body.email)
    except AlreadyMemberError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="User is already a member of this account",
        ) from exc
    except InvitationAlreadyPendingError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="An invitation is already pending for this email",
        ) from exc
    except TooManyInvitationsError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum pending invitations reached",
        ) from exc
    # Re-fetch the invitation to return full details
    invitations = svc.get_invitations(account_id)
    match = next(
        (i for i in invitations if i.email == body.email),
        None,
    )
    if match is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR)
    return InviteResponse(
        id=str(match.id),
        email=match.email,
        status=match.status,
        created_at=match.created_at.isoformat(),
    )


@router.get(
    "/invitations",
    response_model=list[InvitationListItem],
)
def list_invitations(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[InvitationListItem]:
    svc = AccountService(session)
    user_repo = UserRepository(session)
    invitations = svc.get_invitations(account_id)
    result = []
    for inv in invitations:
        inviter = user_repo.get_by_id(inv.invited_by_user_id)
        result.append(
            InvitationListItem(
                id=str(inv.id),
                email=inv.email,
                status=inv.status,
                invited_by=InvitedByUser(
                    id=str(inviter.id) if inviter else "",
                    name=inviter.name if inviter else "Unknown",
                ),
                created_at=inv.created_at.isoformat(),
            )
        )
    return result


@router.delete(
    "/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def cancel_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    svc = AccountService(session)
    try:
        svc.cancel_invitation(account_id, invitation_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc


@router.get("/members", response_model=list[MemberResponse])
def list_members(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[MemberResponse]:
    svc = AccountService(session)
    members = svc.get_members(account_id)
    return [
        MemberResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url or "",
            joined_at=membership.joined_at.isoformat(),
        )
        for membership, user in members
    ]


@router.get(
    "/invitations/incoming",
    response_model=list[IncomingInvitationItem],
)
def list_incoming_invitations(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> list[IncomingInvitationItem]:
    svc = AccountService(session)
    items = svc.get_incoming_invitations(user_id)
    return [
        IncomingInvitationItem(
            id=str(item["invitation"].id),
            account_name=(item["account"].name if item["account"] else "Unknown"),
            invited_by=InvitedByUser(
                id=str(item["inviter"].id) if item["inviter"] else "",
                name=item["inviter"].name if item["inviter"] else "Unknown",
            ),
            created_at=item["invitation"].created_at.isoformat(),
            your_phone_count=item["your_phone_count"],
            your_account_name=item["your_account_name"],
        )
        for item in items
    ]


@router.post(
    "/invitations/{invitation_id}/accept",
    status_code=status.HTTP_204_NO_CONTENT,
)
def accept_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> None:
    svc = AccountService(session)
    try:
        svc.accept_invitation(invitation_id, user_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc


@router.post(
    "/invitations/{invitation_id}/decline",
    status_code=status.HTTP_204_NO_CONTENT,
)
def decline_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> None:
    svc = AccountService(session)
    try:
        svc.decline_invitation(invitation_id, user_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc


@router.delete(
    "/members/{target_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    target_user_id: uuid.UUID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    svc = AccountService(session)
    try:
        svc.remove_member(account_id, target_user_id)
    except MemberNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        ) from exc
    except LastMemberError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the last member of an account",
        ) from exc
