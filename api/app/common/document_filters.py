"""What the invoice, expense and purchase order lists can all be narrowed by."""

from enum import StrEnum
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, Field

from app.common.currencies import CurrencyCode

STATUSES_HELP = (
    "Any of several statuses (repeat the parameter); takes precedence over `status`"
)

CurrencyFilter = Annotated[
    CurrencyCode | None, Query(description="Only documents in this currency")
]


class DocumentFilterParams[Status: StrEnum](BaseModel):
    """The filters every document list shares; each list adds its own."""

    status: Status | None = Field(None, description="Filter by status")
    statuses: list[Status] | None = Field(None, description=STATUSES_HELP)
    currency: CurrencyCode | None = Field(None, description="Filter by currency")

    model_config = {"populate_by_name": True}

    @property
    def wanted_statuses(self) -> list[str]:
        """The statuses asked for, however they were; empty means any."""
        wanted = self.statuses or ([self.status] if self.status else [])
        return [status.value for status in wanted]
