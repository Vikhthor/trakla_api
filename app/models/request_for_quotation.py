from sqlmodel import Field, SQLModel, Relationship
from enum import Enum
from typing import Optional
from datetime import datetime
import uuid
from .organization import Organization
from .rfq_vendors import RFQVendors
from .order_item import OrderItem

class RFQStatus(str, Enum):
    draft = "Draft"
    submitted = "Submitted"
    cancelled = "Cancelled"

class RequestForQuotation(SQLModel, table=True):
    __tablename__ = "request_for_quotation"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    issued_date: datetime | None = Field(default_factory=datetime.now)
    valid_until: datetime | None = Field(default=None)
    description: str | None = Field(default=None)
    status: RFQStatus | None = Field(default="Draft")
    workflow_status: str | None = Field(default=None)
    order_items: list[OrderItem] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[OrderItem.rfq_id]"}
    )
    document: "File" = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(RequestForQuotation.id == foreign(File.record_id), "
                "File.record_type == 'Request For Quotation', "
                "File.record_field == 'document')"
            ),
            "viewonly": True
        }
    )
    email_template_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="email_template.id")
    email_template: Optional["EmailTemplate"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[RequestForQuotation.email_template_id]"})
    vendors: list["Vendor"] = Relationship(
        link_model=RFQVendors,
        sa_relationship_kwargs={
            "primaryjoin": "RequestForQuotation.id == RFQVendors.rfq_id",
            "secondaryjoin": "Vendor.id == RFQVendors.vendor_id",
        }
    )
    organization_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="organization.id")
    organization: Organization | None = Relationship(sa_relationship_kwargs={"foreign_keys": "[RequestForQuotation.organization_id]"})
    owner_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    created_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[RequestForQuotation.owner_id]"})
    created_at: datetime | None  = Field(default_factory=datetime.now)
    modifier_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    updated_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[RequestForQuotation.modifier_id]"})
    updated_at: datetime | None  = Field(default_factory=datetime.now)