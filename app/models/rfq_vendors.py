from sqlmodel import Field, SQLModel, Relationship
from enum import Enum
from typing import Optional
from datetime import datetime
import uuid

class RFQVendors(SQLModel, table=True):
    __tablename__ = "rfq_vendors"
    rfq_id: uuid.UUID | None = Field(default=None, foreign_key="request_for_quotation.id", primary_key=True)
    vendor_id: uuid.UUID | None = Field(default=None, foreign_key="vendor.id", primary_key=True)
    email_sent: bool | None = Field(default=False)
    owner_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    created_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[RFQVendors.owner_id]"})
    created_at: datetime | None  = Field(default_factory=datetime.now)
    modifier_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    updated_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[RFQVendors.modifier_id]"})
    updated_at: datetime | None  = Field(default_factory=datetime.now)