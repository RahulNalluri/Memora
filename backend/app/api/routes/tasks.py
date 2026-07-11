from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.task import TaskAction, TaskRead, TaskUpdateRequest
from backend.app.services.task import (
    InvalidTaskStatusError,
    TaskNotFoundError,
    TaskService,
)


router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskRead])
def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = False,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[TaskRead]:
    task_service = TaskService(db=db)

    try:
        return task_service.list_tasks(
            status=status_filter,
            include_archived=include_archived,
            user_id=user_id,
        )
    except InvalidTaskStatusError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    task_id: int,
    request: TaskUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> TaskRead:
    task_service = TaskService(db=db)

    try:
        if request.action == TaskAction.COMPLETE:
            return task_service.mark_completed(task_id=task_id, user_id=user_id)

        if request.action == TaskAction.MARK_PENDING:
            return task_service.mark_pending(task_id=task_id, user_id=user_id)

        if request.action == TaskAction.ARCHIVE:
            return task_service.archive_task(task_id=task_id, user_id=user_id)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported task action: {request.action}",
        )
    except TaskNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
