from fastapi import FastAPI, Query, Path, Depends, HTTPException, status, APIRouter, Header, Response
from pydantic import BaseModel, AfterValidator, Field
from enum import Enum
from typing import Annotated, Literal
import random
from datetime import datetime
from uuid import UUID
from ..db import engine, Session, get_db, select, col, or_
from ..models import PaymentRequest, User, OrderItem, Currency
from ..utils import FilterParams, get_current_user, get_datetime

class PaymentRequestFilterParams(FilterParams):
    organization_id: UUID

class PaymentRequestPrintParams(FilterParams):
    print_format: str | None = "default"

class PaymentRequestPartyType(str, Enum):
    payment_request = "Customer"
    employee = "Employee"
    vendor = "Vendor"

class PaymentRequestType(str, Enum):
    procurement = "Procurement"
    maintenance: "Maintenance"

class OrderItems(BaseModel):
    item_name: str
    currency: str | None = None
    quantity: float
    unit_price: float

class PaymentRequestModel(BaseModel):
    model_config = {"extra": "forbid"}
    party_type: PaymentRequestPartyType
    party_id: UUID
    transaction_date: datetime
    description: str | None = None
    payment_reference: str | None = None
    status: str
    request_type: PaymentRequestType | None = "Procurement"
    currency: Currency | None = "NGN"
    total_amount: float | None = 0
    order_items: list[OrderItems]
    bank_name: str | None = None
    account_number: str | None = None
    account_name: str | None = None
    email_template_id: UUID | None = None
    organization_id: UUID | None


router = APIRouter(
    prefix="/v1/payment_requests",
    tags=["payment_requests"],
    responses={404: {"description": "Payment request not found"}},
)

@router.get("/{request_id}")
async def get_payment_request(
    request_id: Annotated[UUID, Path(title="The ID of the payment request to get")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get single payment request
    """
    payment_request = db.exec(select(PaymentRequest).where(
        PaymentRequest.id == request_id,
        PaymentRequest.organization_id == current_user.organization.id
    )).first()
    if not payment_request:
        raise HTTPException(status_code=404, detail="Payment request not found")
    return payment_request

@router.get("/")
async def get_payment_requests(
    filter_query: Annotated[PaymentRequestFilterParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get filtered payment_requests
    """
    limit = filter_query.limit
    offset = filter_query.offset
    if filter_query.page and not offset:
        offset = limit*(filter_query.page - 1)
    statement = select(PaymentRequest).where(
        PaymentRequest.organization_id == current_user.organization_id
    ).offset(offset).limit(limit)
    payment_requests = db.exec(statement).all()
    return payment_requests

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_payment_request(
    payment_request: PaymentRequestModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> PaymentRequest:
    """
       Create new payment request
    """
    order_items = []
    items = payment_request.order_items or []
    for itm in items:
        order_items.append(OrderItem(
            item_name = itm.item_name,
            currency = itm.currency or payment_request.currency,
            quantity = itm.quantity,
            unit_price = itm.unit_price,
            total_cost = itm.quantity * itm.unit_price,
            organization_id = current_user.organization_id
        ))
    
    new_request = PaymentRequest(
        party_type = payment_request.party_type,
        party_id = payment_request.party_id,
        transaction_date = payment_request.transaction_date,
        description = payment_request.description,
        payment_reference = payment_request.payment_reference,
        status = payment_request.status,
        request_type = payment_request.request_type,
        order_items = order_items,
        total_amount = payment_request.total_amount,
        bank_name = payment_request.bank_name,
        account_number = payment_request.account_number,
        account_name = payment_request.account_name,
        email_template_id = payment_request.email_template_id,
        organization_id = payment_request.organization_id,
        created_at=get_datetime(),
        updated_at=get_datetime()
    )
    db.add(new_request)
    db.commit()
    db.refresh(new_request)
    return new_request

@router.put("/{request_id}", status_code=status.HTTP_200_OK)
async def update_payment_request(
    request_id: Annotated[UUID, Path(title="The ID of the payment request to update")],
    payment_request: PaymentRequestModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> PaymentRequest:
    """
        Update existing payment_request
    """
    current_payment_request = db.get(PaymentRequest, request_id)
    if not current_payment_request:
        raise HTTPException(status_code=404, detail="Payment request not found")
    payment_request_dict = payment_request.model_dump(exclude_unset=True)
    for k, v in payment_request_dict.items():
        if k == 'organization_id':
            continue
        if k == "order_items":
            current_payment_request.order_items = []
            for itm in v:
                current_payment_request.order_items.append(
                    OrderItem(
                        item_name = itm.get("item_name"),
                        currency = itm.get("currency") or payment_request_dict.get("currency"),
                        quantity = itm.get("quantity"),
                        unit_price = itm.get("unit_price"),
                        total_cost = itm.get("quantity") * itm.get("unit_price"),
                        organization_id = current_user.organization_id
                    )
                )
            continue
        current_payment_request.sqlmodel_update({k: v})
    current_payment_request.updated_at = get_datetime()
    db.add(current_payment_request)
    db.commit()
    db.refresh(current_payment_request)
    return current_payment_request

@router.get("/print/{request_id}", status_code=status.HTTP_200_OK)
async def download_payment_request(
    request_id: Annotated[UUID, Path(title="The ID of the payment request to update")],
    filter_query: Annotated[PaymentRequestPrintParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
        Download PDF document
    """
    from ..pdf import download_pdf

    password = filter_query.password
    print_format = "payment-voucher - cancelled"
    doc_data = {"status": "Cancelled"}
    pdf = download_pdf(doc_data, print_format)
    return Response(content=pdf, media_type="application/pdf")

# @app.get("/legacy/")
# def get_legacy_data():
#     data = """<?xml version="1.0"?>
#     <shampoo>
#     <Header>
#         Apply shampoo here.
#     </Header>
#     <Body>
#         You'll have to use soap here.
#     </Body>
#     </shampoo>
#     """
#     return Response(content=data, media_type="application/xml")

#######

# from fastapi.responses import FileResponse
# some_file_path = "large-video-file.mp4"
# app = FastAPI()

# @app.get("/")
# async def main():
#     return FileResponse(some_file_path)