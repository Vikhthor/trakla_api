from fastapi import FastAPI, Query, Path, Depends, HTTPException, status, APIRouter, Header
from pydantic import BaseModel, AfterValidator, Field
from enum import Enum
from typing import Annotated, Literal
import random
from datetime import datetime
from uuid import UUID
from ..db import engine, Session, get_db, select, col, or_
from ..models import RequestForQuotation, User, OrderItem, Currency, Vendor
from ..utils import FilterParams, get_current_user, get_datetime

class RequestForQuotationFilterParams(FilterParams):
    organization_id: UUID

class OrderItems(BaseModel):
    item_name: str
    currency: str | None = None
    quantity: float
    unit_price: float

class RequestForQuotationModel(BaseModel):
    model_config = {"extra": "forbid"}
    issued_date: datetime
    valid_until: datetime
    description: str | None = None
    status: str
    order_items: list[OrderItems]
    vendor_ids: list[UUID]
    email_template_id: UUID | None = None
    organization_id: UUID | None


router = APIRouter(
    prefix="/v1/rfq",
    tags=["request_for_quotation"],
    responses={404: {"description": "Request for Quotation not found"}},
)

@router.get("/{rfq_id}")
async def get_request_for_quotation(
    rfq_id: Annotated[UUID, Path(title="The ID of the request_for_quotation to get")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get single request_for_quotation
    """
    request_for_quotation = db.exec(select(RequestForQuotation).where(
        RequestForQuotation.id == rfq_id,
        RequestForQuotation.organization_id == current_user.organization.id
    )).first()
    if not request_for_quotation:
        raise HTTPException(status_code=404, detail="Request for Quotation not found")
    return request_for_quotation

@router.get("/")
async def get_request_for_quotations(
    filter_query: Annotated[RequestForQuotationFilterParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get filtered request_for_quotations
    """
    limit = filter_query.limit
    offset = filter_query.offset
    if filter_query.page and not offset:
        offset = limit*(filter_query.page - 1)
    statement = select(RequestForQuotation).where(
        RequestForQuotation.organization_id == current_user.organization_id
    ).offset(offset).limit(limit)
    request_for_quotations = db.exec(statement).all()
    return request_for_quotations

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_request_for_quotation(
    request_for_quotation: RequestForQuotationModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> RequestForQuotation:
    """
       Create new request_for_quotation
    """
    order_items = []
    items = request_for_quotation.order_items or []
    for itm in items:
        order_items.append(OrderItem(
            item_name = itm.item_name,
            currency = itm.currency or request_for_quotation.currency,
            quantity = itm.quantity,
            unit_price = itm.unit_price,
            total_cost = itm.quantity * itm.unit_price,
            organization_id = current_user.organization_id
        ))

    vendors = []
    rfq_vendor_ids = request_for_quotation.vendor_ids or []
    for rfq_vendor_id in rfq_vendor_ids:
        vendor = db.exec(select(Vendor).where(Vendor.id == rfq_vendor_id).first())
        if vendor:
            vendors.append(vendor)
    
    new_request_for_quotation = RequestForQuotation(
        issued_date = request_for_quotation.issued_date,
        valid_until = request_for_quotation.valid_until,
        description = request_for_quotation.description,
        status = request_for_quotation.status,
        order_items = order_items,
        vendors = vendors,
        email_template_id = request_for_quotation.email_template_id,
        organization_id = request_for_quotation.organization_id,
        created_at=get_datetime(),
        updated_at=get_datetime()
    )
    db.add(new_request_for_quotation)
    db.commit()
    db.refresh(new_request_for_quotation)
    return new_request_for_quotation

@router.put("/{rfq_id}", status_code=status.HTTP_200_OK)
async def update_request_for_quotation(
    rfq_id: Annotated[UUID, Path(title="The ID of the request_for_quotation to update")],
    request_for_quotation: RequestForQuotationModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> RequestForQuotation:
    """
        Update existing request_for_quotation
    """
    current_request_for_quotation = db.get(RequestForQuotation, rfq_id)
    if not current_request_for_quotation:
        raise HTTPException(status_code=404, detail="Request for Quotation not found")
    request_for_quotation_dict = request_for_quotation.model_dump(exclude_unset=True)
    for k, v in request_for_quotation_dict.items():
        if k == 'organization_id':
            continue
        if k == 'vendor_ids':
            vendors = []
            vendor_ids = v or []
            for vendor_id in vendor_ids:
                vendor = db.exec(select(Vendor).where(Vendor.id == vendor_id).first())
                if vendor:
                    vendors.append(vendor)
            current_request_for_quotation.vendors = vendors
            continue
        if k == "order_items":
            current_request_for_quotation.order_items = []
            for itm in v:
                current_request_for_quotation.order_items.append(
                    OrderItem(
                        item_name = itm.get("item_name"),
                        currency = itm.get("currency") or request_for_quotation_dict.get("currency"),
                        quantity = itm.get("quantity"),
                        unit_price = itm.get("unit_price"),
                        total_cost = itm.get("quantity") * itm.get("unit_price"),
                        organization_id = current_user.organization_id
                    )
                )
            continue
        current_request_for_quotation.sqlmodel_update({k: v})
    current_request_for_quotation.updated_at = get_datetime()
    db.add(current_request_for_quotation)
    db.commit()
    db.refresh(current_request_for_quotation)
    return current_request_for_quotation