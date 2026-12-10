from sqlmodel import Field, SQLModel, Relationship
from typing import Optional
from datetime import datetime
import uuid
from .user import User

class EmailTemplate(SQLModel, table=True):
    __tablename__ = "email_template"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    template_name: str
    subject: str
    use_html: bool | None = Field(default=False)
    message: str | None = Field(default=None)
    message_html: str | None = Field(default=None)
    organization_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="organization.id")
    created_at: datetime | None  = Field(default_factory=datetime.now)
    owner_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    created_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[EmailTemplate.owner_id]"})
    modifier_id: uuid.UUID | None = Field(default=None, index=True, foreign_key="user.id")
    updated_by: Optional["User"] = Relationship(sa_relationship_kwargs={"foreign_keys": "[EmailTemplate.modifier_id]"})
    updated_at: datetime | None  = Field(default_factory=datetime.now)