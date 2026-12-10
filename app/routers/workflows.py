from fastapi import FastAPI, Query, Path, Depends, HTTPException, status, APIRouter, Header
from pydantic import BaseModel, AfterValidator, Field
from enum import Enum
from typing import Annotated, Literal
import random
from datetime import datetime
from uuid import UUID
from ..db import engine, Session, get_db, select, col, or_
from ..models import Workflow, WorkflowState, WorkflowTransition, User, UserRole
from ..utils import FilterParams, get_current_user, get_datetime
import sqlalchemy
from sqlalchemy.orm import joinedload, selectinload

class WorkflowFilterParams(FilterParams):
    organization_id: UUID

class WorkflowTransitionModel(BaseModel):
    workflow_state: str | None = None
    workflow_action: str
    next_workflow_state_id: UUID | None = None
    next_workflow_state_name: str | None = None
    allowed_action_roles: list[UUID] | None = None
    allowed_action_users: list[UUID] | None = None
    allowed_edit_roles: list[UUID] | None = None
    allowed_edit_users: list[UUID] | None = None
    allow_self_approval: bool | None = None
    editor_position: str | None = None

class WorkflowModel(BaseModel):
    model_config = {"extra": "forbid"}
    workflow_name: str
    workflow_type: str | None = None
    is_active: bool | None = True
    send_email_alert: bool | None = True
    workflow_states: list[str] | None = None
    workflow_transitions: list[WorkflowTransitionModel] | None = None
    organization_id: UUID | None


router = APIRouter(
    prefix="/v1/workflows",
    tags=["workflows"],
    # dependencies=[Depends(get_token_header)],
    responses={404: {"description": "Workflow not found"}},
)

@router.get("/{workflow_id}")
async def get_workflow(
    workflow_id: Annotated[UUID, Path(title="The ID of the workflow to get")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get single workflow
    """
    workflow = db.exec(select(Workflow).where(
        Workflow.id == workflow_id,
        Workflow.organization_id == current_user.organization.id
    )).first()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    resp_data = {
        **workflow.model_dump(),
        "workflow_transitions": workflow.workflow_transitions,
        "created_by": workflow.created_by
    }
    return resp_data

@router.get("/")
async def get_workflows(
    filter_query: Annotated[WorkflowFilterParams, Query()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
       Get filtered workflows
    """
    limit = filter_query.limit
    offset = filter_query.offset
    if filter_query.page and not offset:
        offset = limit*(filter_query.page - 1)
    statement = select(Workflow).where(
        Workflow.organization_id == current_user.organization_id
    ).offset(offset).limit(limit).options(selectinload(Workflow.created_by))
    workflows = db.exec(statement).all()
    resp_data = [{
        **workflow.model_dump(),
        "created_by": workflow.created_by
    } for workflow in workflows]
    return resp_data

def create_workflow_transitions(transitions, db, current_user):
    workflow_transitions = []
    if transitions:
        for workflow_transition in transitions:
            allowed_action_roles = []
            allowed_action_users = []
            allowed_edit_roles = []
            allowed_edit_users = []

            if not workflow_transition.workflow_state:
                continue

            action_role_ids = transitions.allowed_action_roles or []
            action_user_ids = transitions.allowed_action_users or []
            edit_role_ids = transitions.allowed_edit_roles or []
            edit_user_ids = transitions.allowed_edit_users or []
            for role_id in action_role_ids:
                role = db.exec(select(UserRole).where(
                    UserRole.id == role_id
                )).first()
                if role:
                    allowed_action_roles.append(role)
            for user_id in action_user_ids:
                user = db.exec(select(User).where(
                    User.id == user_id
                )).first()
                if user:
                    allowed_action_users.append(user)
            for role_id in edit_role_ids:
                role = db.exec(select(UserRole).where(
                    UserRole.id == role_id
                )).first()
                if role:
                    allowed_edit_roles.append(role)
            for user_id in edit_user_ids:
                user = db.exec(select(User).where(
                    User.id == user_id
                )).first()
                if user:
                    allowed_edit_users.append(user)

            transition = WorkflowTransition(
                workflow_state = workflow_transition.workflow_state,
                workflow_action = workflow_transition.workflow_action,
                next_workflow_state = workflow_transition.next_workflow_state,
                allowed_action_roles = allowed_action_roles,
                allowed_action_users = allowed_action_users,
                allowed_edit_roles = allowed_edit_roles,
                allowed_edit_users = allowed_edit_users,
                allow_self_approval = workflow_transition.allow_self_approval,
                editor_position = workflow_transition.editor_position,
                owner_id=current_user.id,
                modifier_id=current_user.id,
                created_at=get_datetime(),
                updated_at=get_datetime()
            )
            workflow_transitions.append(transition)
    return workflow_transitions

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    workflow: WorkflowModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> Workflow:
    """
       Create new workflow
    """
    workflow_transitions = create_workflow_transitions(
        workflow.workflow_transitions,
        current_user,
        db
    )
    workflow = Workflow(
        workflow_name = workflow.workflow_name,
        workflow_type = workflow.workflow_type,
        is_active = workflow.is_active,
        send_email_alert = workflow.send_email_alert,
        workflow_transitions = workflow_transitions,
        organization_id = workflow.organization_id or current_user.organization_id,
        owner_id=current_user.id,
        modifier_id=current_user.id,
        created_at=get_datetime(),
        updated_at=get_datetime()
    )
    try:
        db.add(workflow)
        db.commit()
        db.refresh(workflow)
        return workflow
    except sqlalchemy.exc.IntegrityError as e:
        # e.args => ('(sqlite3.IntegrityError) UNIQUE constraint failed: workflow.phone',)
        duplicate_field = e.args[0].split('.')[-1]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, 
            detail=f"Duplicate entry for {duplicate_field}: {workflow.model_dump().get('phone')}"
        ) from e


@router.put("/{workflow_id}", status_code=status.HTTP_200_OK)
async def update_workflow(
    workflow_id: Annotated[UUID, Path(title="The ID of the workflow to update")],
    workflow: WorkflowModel, 
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> Workflow:
    """
        Update existing workflow
    """
    current_workflow = db.get(Workflow, workflow_id)
    if not current_workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if current_workflow.organization_id != current_user.organization_id:
        return current_workflow
    workflow_dict = workflow.model_dump(exclude_unset=True)
    for k, v in workflow_dict.items():
        if k == 'organization_id':
            continue

        if k == 'workflow_transitions':
            current_workflow.workflow_transitions = create_workflow_transitions(
                v, current_user, db
            )
            continue
        current_workflow.sqlmodel_update({k: v})
    
    current_workflow.updated_at = get_datetime()
    current_workflow.modifier_id = current_user.id
    db.add(current_workflow)
    db.commit()
    db.refresh(current_workflow)
    return current_workflow

@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: Annotated[UUID, Path(title="The ID of the workflow to delete")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
) -> None:
    """
        Delete existing workflow
    """
    current_workflow = db.get(Workflow, workflow_id)
    if not current_workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if current_workflow.organization_id != current_user.organization_id:
        return
    db.delete(current_workflow)
    db.commit()
    return