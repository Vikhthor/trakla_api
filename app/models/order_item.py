from sqlmodel import Field, SQLModel, Relationship
from datetime import datetime
import uuid

class OrderItem(SQLModel, table=True):
    __tablename__ = "order_item"
    # id: int | None = Field(default=None, primary_key=True)
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_name: str
    image: "File" = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": (
                "and_(OrderItem.id == foreign(File.record_id), "
                "File.record_type == 'Order Item', "
                "File.record_field == 'image')"
            ),
            "viewonly": True
        }
    )
    uom: str | None = Field(default=None)
    quantity: float
    currency: str
    unit_price: float
    total_cost: float
    work_order_id: uuid.UUID | None  = Field(default=None, index=True, foreign_key="work_order.id")
    schedule_id: uuid.UUID | None  = Field(default=None, index=True, foreign_key="maintenance_schedule.id")
    rfq_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="request_for_quotation.id")
    quotation_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="quotation.id")
    payment_request_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="payment_request.id")
    organization_id: uuid.UUID | None  = Field(default=None, index=True, foreign_key="organization.id")
    created_at: datetime | None  = Field(default_factory=datetime.now)
    updated_at: datetime | None  = Field(default_factory=datetime.now)