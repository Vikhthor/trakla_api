from fastapi import FastAPI, Query, Path, Depends, HTTPException, status, APIRouter, Header
from pydantic import BaseModel, AfterValidator, Field
from enum import Enum
from typing import Annotated, Literal
import random
from datetime import datetime
from uuid import UUID
from ..db import engine, Session, get_db, select, col, or_
from ..models import Quotation, User, OrderItem, Currency
from ..utils import FilterParams, get_current_user, get_datetime

class QuotationFilterParams(FilterParams):
    organization_id: UUID

class QuotationPartyType(str, Enum):
    customer = "Customer"

class QuotationType(str, Enum):
    sales = "Sales"
    maintenance: "Maintenance"

class OrderItems(BaseModel):
    item_name: str
    currency: str | None = None
    quantity: float
    unit_price: float

class QuotationModel(BaseModel):
    model_config = {"extra": "forbid"}
    party_type: QuotationPartyType
    party_id: UUID
    issued_date: datetime
    valid_until: datetime
    description: str | None = None
    status: str
    order_type: QuotationType | None = "Procurement"
    currency: Currency | None = "NGN"
    total_amount: float | None = 0
    order_items: list[OrderItems]
    email_template_id: UUID | None = None
    organization_id: UUID | None


router = APIRouter(
    prefix="/v1/quotations",
    tags=["quotations"],
    responses={404: {"description": "Quotation not found"}},
)

@router.get("/{quotation_id}")
async def get_quotation(
    quotation_id: Annotated[UUID, Path(title="The ID of the quotation to get")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get single quotation
    """
    quotation = db.exec(select(Quotation).where(
        Quotation.id == quotation_id,
        Quotation.organization_id == current_user.organization.id
    )).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    return quotation

@router.get("/")
async def get_quotations(
    filter_query: Annotated[QuotationFilterParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get filtered quotations
    """
    limit = filter_query.limit
    offset = filter_query.offset
    if filter_query.page and not offset:
        offset = limit*(filter_query.page - 1)
    statement = select(Quotation).where(
        Quotation.organization_id == current_user.organization_id
    ).offset(offset).limit(limit)
    quotations = db.exec(statement).all()
    return quotations

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_quotation(
    quotation: QuotationModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> Quotation:
    """
       Create new quotation
    """
    order_items = []
    items = quotation.order_items or []
    for itm in items:
        order_items.append(OrderItem(
            item_name = itm.item_name,
            currency = itm.currency or quotation.currency,
            quantity = itm.quantity,
            unit_price = itm.unit_price,
            total_cost = itm.quantity * itm.unit_price,
            organization_id = current_user.organization_id
        ))
    
    new_quotation = Quotation(
        party_type = quotation.party_type,
        party_id = quotation.party_id,
        issued_date = quotation.issued_date,
        valid_until = quotation.valid_until,
        description = quotation.description,
        status = quotation.status,
        order_type = quotation.order_type,
        order_items = order_items,
        total_amount = quotation.total_amount,
        email_template_id = quotation.email_template_id,
        organization_id = quotation.organization_id,
        created_at=get_datetime(),
        updated_at=get_datetime()
    )
    db.add(new_quotation)
    db.commit()
    db.refresh(new_quotation)
    return new_quotation

@router.put("/{quotation_id}", status_code=status.HTTP_200_OK)
async def update_quotation(
    quotation_id: Annotated[UUID, Path(title="The ID of the quotation to update")],
    quotation: QuotationModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> Quotation:
    """
        Update existing quotation
    """
    current_quotation = db.get(Quotation, quotation_id)
    if not current_quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    quotation_dict = quotation.model_dump(exclude_unset=True)
    for k, v in quotation_dict.items():
        if k == 'organization_id':
            continue
        if k == "order_items":
            current_quotation.order_items = []
            for itm in v:
                current_quotation.order_items.append(
                    OrderItem(
                        item_name = itm.get("item_name"),
                        currency = itm.get("currency") or quotation_dict.get("currency"),
                        quantity = itm.get("quantity"),
                        unit_price = itm.get("unit_price"),
                        total_cost = itm.get("quantity") * itm.get("unit_price"),
                        organization_id = current_user.organization_id
                    )
                )
            continue
        current_quotation.sqlmodel_update({k: v})
    current_quotation.updated_at = get_datetime()
    db.add(current_quotation)
    db.commit()
    db.refresh(current_quotation)
    return current_quotation