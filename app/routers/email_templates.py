from fastapi import FastAPI, Query, Path, Depends, HTTPException, status, APIRouter, Header
from pydantic import BaseModel, AfterValidator, Field
from enum import Enum
from typing import Annotated, Literal
import random
from datetime import datetime
from uuid import UUID
from ..db import engine, Session, get_db, select, col, or_
from ..models import EmailTemplate, User
from ..utils import FilterParams, get_current_user, get_datetime

class EmailTemplateFilterParams(FilterParams):
    organization_id: UUID

class EmailTemplateModel(BaseModel):
    model_config = {"extra": "forbid"}
    template_name: str
    subject: str
    use_html: bool | None = False
    message: str | None = None
    message_html: str | None = None
    organization_id: UUID | None


router = APIRouter(
    prefix="/v1/email_templates",
    tags=["email_templates"],
    # dependencies=[Depends(get_token_header)],
    responses={404: {"description": "Email template not found"}},
)

@router.get("/{template_id}")
async def get_email_template(
    template_id: Annotated[UUID, Path(title="The ID of the email template to get")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get single email template
    """
    email_template = db.exec(select(EmailTemplate).where(
        EmailTemplate.id == template_id,
        EmailTemplate.organization_id == current_user.organization.id
    )).first()
    if not email_template:
        raise HTTPException(status_code=404, detail="Email template not found")
    return email_template

@router.get("/")
async def get_email_templates(
    filter_query: Annotated[EmailTemplateFilterParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get filtered templates
    """
    limit = filter_query.limit
    offset = filter_query.offset
    if filter_query.page and not offset:
        offset = limit*(filter_query.page - 1)
    statement = select(EmailTemplate).where(
        EmailTemplate.organization_id == current_user.organization_id
    ).offset(offset).limit(limit)
    # statement = select(Hero).where(Hero.name == "Spider-Boy")
    templates = db.exec(statement).all()
    return templates

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_email_template(
    email_template: EmailTemplateModel, 
    db: Annotated[Session, Depends(get_db)]
) -> EmailTemplate:
    """
       Create new email template
    """
    template = EmailTemplate(
        template_name = email_template.template_name,
        subject = email_template.subject,
        use_html = email_template.use_html,
        message = email_template.message,
        message_html = email_template.message_html,
        organization_id = email_template.organization_id,
        created_at=get_datetime(),
        updated_at=get_datetime()
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template

@router.put("/{template_id}", status_code=status.HTTP_200_OK)
async def update_email_template(
    template_id: Annotated[UUID, Path(title="The ID of the email template to update")],
    email_template: EmailTemplateModel, 
    db: Annotated[Session, Depends(get_db)]
) -> EmailTemplate:
    """
        Update existing customer
    """
    current_email_template = db.get(EmailTemplate, template_id)
    if not current_email_template:
        raise HTTPException(status_code=404, detail="Email template not found")
    email_template_dict = email_template.model_dump(exclude_unset=True)
    for k, v in email_template_dict.items():
        if k == 'organization_id':
            continue
        current_email_template.sqlmodel_update({k: v})
    current_email_template.updated_at = get_datetime()
    db.add(current_email_template)
    db.commit()
    db.refresh(current_email_template)
    return current_email_template