from sqlmodel import Field, SQLModel, Relationship
from enum import Enum
from typing import Optional
from datetime import datetime
import uuid
from .organization import Organization
from .order_item import OrderItem

class PaymentRequestStatus(str, Enum):
    draft = "Draft"
    submitted = "Submitted" # if employee
    initiated = "Initiated" # if vendor
    cancelled = "Cancelled"
    paid = "Paid"

class PaymentRequestPartyType(str, Enum):
    customer = "Customer"
    employee = "Employee"
    vendor = "Vendor"

class PaymentRequestType(str, Enum):
    procurement = "Procurement"
    maintenance: "Maintenance"

class PaymentRequest(SQLModel, table=True):
    __tablename__ = "payment_request"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    party_type: PaymentRequestPartyType | None = Field(default="Customer")
    party_id: uuid.UUID | None = None
    transaction_date: datetime | None = Field(default_factory=datetime.now)
    description: str | None = Field(default=None)
    payment_reference: str | None = Field(default=None)
    status: PaymentRequestStatus | None = Field(default="Draft")
    workflow_status: str | None = Field(default=None)
    request_type: PaymentRequestType | None = Field(default="Procurement")
    order_items: list[OrderItem] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[OrderItem.payment_request_id]"}
    )
    currency: str | None = Field(default=None)
    total_amount: float | None = Field(default=0)
    document: "File" = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(PaymentRequest.id == foreign(File.record_id), "
                "File.record_type == 'Payment Request', "
                "File.record_field == 'document')"
            ),
            "viewonly": True
        }
    )
    attachments: list["File"] = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(PaymentRequest.id == foreign(File.record_id), "
                "File.record_type == 'Payment Request', "
                "File.record_field == 'attachments')"
            ),
            "viewonly": True,
            "uselist": True,
        }
    )
    bank_name: str | None = Field(default=None)
    account_number: str | None = Field(default=None)
    account_name: str | None = Field(default=None)
    email_template_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="email_template.id")
    email_template: Optional["EmailTemplate"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[PaymentRequest.email_template_id]"})
    organization_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="organization.id")
    organization: Organization | None = Relationship(sa_relationship_kwargs={"foreign_keys": "[PaymentRequest.organization_id]"})
    owner_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    created_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[PaymentRequest.owner_id]"})
    created_at: datetime | None  = Field(default_factory=datetime.now)
    modifier_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    updated_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[PaymentRequest.modifier_id]"})
    updated_at: datetime | None  = Field(default_factory=datetime.now)