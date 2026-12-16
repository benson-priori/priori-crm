"""Request and response models for organisation members."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic.alias_generators import to_camel

MemberRole = Literal["admin", "manager", "member"]
MemberStatus = Literal["invited", "active", "deactivated"]


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Member(_Camel):
    user_id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    role: MemberRole
    status: MemberStatus
    invited_at: datetime | None = None
    joined_at: datetime
    is_you: bool = False


class MembersResponse(_Camel):
    members: list[Member]
    roles: list[MemberRole]


class MemberInvite(_Camel):
    email: EmailStr = Field(..., max_length=255)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    role: MemberRole = "member"

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a name")
        return value


class MemberUpdate(_Camel):
    """Change a member's role, or deactivate or reactivate them."""

    role: MemberRole | None = None
    status: Literal["active", "deactivated"] | None = None


class PersonResponse(BaseModel):
    """A person as lists show them: name and initials."""

    id: uuid.UUID
    name: str
    initials: str

    @classmethod
    def of(cls, user: Any) -> "PersonResponse":
        """From a user, or any row with ``id``, ``first_name``, ``last_name``."""
        names = [part for part in (user.first_name, user.last_name) if part]
        return cls(
            id=user.id,
            name=" ".join(names),
            initials="".join(part[0] for part in names).upper(),
        )
