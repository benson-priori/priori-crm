"""Organisation members API (Admin only).

List members, invite people, change a member's role, deactivate or
reactivate them, remove them, and resend a pending invitation. Every
change is audited and appears under Settings > History. Everything acts on
the organisation the request is in; a person's account and their other
organisations are never changed.
"""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.common.dependencies import MembersServiceDep, require_role
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import UserRole
from app.modules.members.schemas import (
    Member,
    MemberInvite,
    MembersResponse,
    MemberUpdate,
)

router = APIRouter(
    route_class=CommitOnSuccessRoute,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)


@router.get(
    "", response_model=MembersResponse, summary="List the organisation's members"
)
def list_members(service: MembersServiceDep) -> MembersResponse:
    return service.list_members()


@router.post(
    "",
    response_model=Member,
    status_code=status.HTTP_201_CREATED,
    summary="Invite someone to the organisation",
    description=(
        "Someone new gets an account and an email with a link to set their "
        "password (valid 7 days); someone who already signs in to another "
        "organisation is emailed a sign-in link and joins at their next "
        "sign-in. Both show as invited. 409 when they are already a member; "
        "422 when the Security settings do not allow the email's domain."
    ),
)
def invite_member(body: MemberInvite, service: MembersServiceDep) -> Member:
    return service.invite(body)


@router.patch(
    "/{user_id}",
    response_model=Member,
    summary="Change a member's role, or deactivate or reactivate them",
    description=(
        "You cannot change yourself, and the organisation always keeps at "
        "least one active admin. Deactivating ends the person's access to "
        "this organisation at their next request."
    ),
)
def update_member(
    user_id: uuid.UUID, body: MemberUpdate, service: MembersServiceDep
) -> Member:
    return service.update(user_id, body)


@router.post(
    "/{user_id}/resend-invitation",
    response_model=Member,
    summary="Email a pending member a new invitation link",
)
def resend_invitation(user_id: uuid.UUID, service: MembersServiceDep) -> Member:
    return service.resend_invitation(user_id)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove someone from the organisation",
    description=(
        "You cannot remove yourself, and the organisation always keeps at least "
        "one active admin. The person's account and the records they created stay."
    ),
)
def remove_member(user_id: uuid.UUID, service: MembersServiceDep) -> Response:
    service.remove(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
