from sqlmodel import Field, SQLModel, Relationship
from enum import Enum
from typing import Optional
from datetime import datetime
import uuid
from .organization import Organization
from .order_item import OrderItem

class QuotationStatus(str, Enum):
    draft = "Draft"
    submitted = "Submitted"
    cancelled = "Cancelled"

class QuotationPartyType(str, Enum):
    customer = "Customer"

class QuotationOrderType(str, Enum):
    sales = "Sales"
    maintenance: "Maintenance"

class Quotation(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    party_type: QuotationPartyType | None = Field(default="Customer")
    party_id: uuid.UUID | None = None
    issued_date: datetime | None = Field(default_factory=datetime.now)
    valid_until: datetime | None = Field(default=None)
    description: str | None = Field(default=None)
    status: QuotationStatus | None = Field(default="Draft")
    workflow_status: str | None = Field(default=None)
    order_type: QuotationOrderType | None = Field(default="Sales")
    order_items: list[OrderItem] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[OrderItem.quotation_id]"}
    )
    currency: str | None = Field(default=None)
    total_amount: float | None = Field(default=0)
    document: "File" = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(Quotation.id == foreign(File.record_id), "
                "File.record_type == 'Quotation', "
                "File.record_field == 'document')"
            ),
            "viewonly": True
        }
    )
    attachments: list["File"] = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(Quotation.id == foreign(File.record_id), "
                "File.record_type == 'Quotation', "
                "File.record_field == 'attachments')"
            ),
            "viewonly": True,
            "uselist": True,
        }
    )
    email_template_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="email_template.id")
    email_template: Optional["EmailTemplate"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[Quotation.email_template_id]"})
    organization_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="organization.id")
    organization: Organization | None = Relationship(sa_relationship_kwargs={"foreign_keys": "[Quotation.organization_id]"})
    owner_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    created_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[Quotation.owner_id]"})
    created_at: datetime | None  = Field(default_factory=datetime.now)
    modifier_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    updated_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[Quotation.modifier_id]"})
    updated_at: datetime | None  = Field(default_factory=datetime.now)