from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.opportunity_preference import (
    OpportunityPreferenceRead,
    OpportunityPreferenceUpsertRequest,
)
from backend.app.services.opportunity_preference import (
    InvalidOpportunityPreferenceError,
    OpportunityPreferenceService,
)


router = APIRouter(
    prefix="/opportunity-preferences",
    tags=["opportunity-preferences"],
)


@router.get("", response_model=OpportunityPreferenceRead)
def get_opportunity_preference(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> OpportunityPreferenceRead:
    service = OpportunityPreferenceService(db=db)
    preference = service.get_preference(user_id=user_id)
    if preference is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Opportunity preferences were not found.",
        )
    return service.to_read_model(preference)


@router.put("", response_model=OpportunityPreferenceRead)
def upsert_opportunity_preference(
    request: OpportunityPreferenceUpsertRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> OpportunityPreferenceRead:
    service = OpportunityPreferenceService(db=db)
    try:
        preference = service.upsert_preference(
            **request.model_dump(),
            user_id=user_id,
        )
    except InvalidOpportunityPreferenceError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    return service.to_read_model(preference)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_opportunity_preference(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> Response:
    OpportunityPreferenceService(db=db).delete_preference(user_id=user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
