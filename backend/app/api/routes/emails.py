from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.email import (
    EmailAccountAction,
    EmailAccountCreateRequest,
    EmailAccountRead,
    EmailAccountUpdateRequest,
    EmailMessageAction,
    EmailMessageCreateRequest,
    EmailMessageRead,
    EmailMessageUpdateRequest,
    EmailStatsRead,
    EmailSyncFailureRead,
    EmailSyncRequest,
    EmailSyncResponse,
)
from backend.app.schemas.gmail_oauth import (
    GmailOAuthCallbackResponse,
    GmailOAuthConnectResponse,
    GmailOAuthDisconnectRequest,
    GmailOAuthDisconnectResponse,
)
from backend.app.services.email import (
    DuplicateEmailAccountError,
    DuplicateEmailMessageError,
    EmailAccountNotFoundError,
    EmailMessageNotFoundError,
    EmailService,
    InvalidEmailAccountDataError,
    InvalidEmailAccountStatusError,
    InvalidEmailMessageCategoryError,
    InvalidEmailMessageDataError,
    InvalidEmailMessageStatusError,
    InvalidEmailStateTransitionError,
)
from backend.app.services.email_provider_registry import (
    EmailProviderRegistry,
    EmailProviderUnavailableError,
    UnsupportedEmailProviderError,
)
from backend.app.services.email_sync import (
    EmailProviderSyncError,
    EmailSyncAccountNotReadyError,
    EmailSyncService,
)
from backend.app.services.gmail_oauth import (
    GmailOAuthConfigError,
    GmailOAuthError,
    GmailOAuthService,
    GmailOAuthStateError,
    GmailOAuthTokenExchangeError,
    GmailOAuthTokenRevokeError,
    GmailOAuthTokenStorageError,
    GmailOAuthUserInfoError,
)


router = APIRouter(prefix="/emails", tags=["emails"])


SENSITIVE_METADATA_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "refresh",
    "access",
    "credential",
)


def _with_utc_datetimes(value):
    datetime_fields = (
        "last_synced_at",
        "created_at",
        "updated_at",
        "archived_at",
        "received_at",
        "action_due_at",
    )

    if isinstance(value, list):
        return [_with_utc_datetimes(item) for item in value]

    for field_name in datetime_fields:
        field_value = getattr(value, field_name, None)

        if (
            isinstance(field_value, datetime)
            and field_value.tzinfo is None
        ):
            setattr(value, field_name, field_value.replace(tzinfo=UTC))

    return value


def _safe_account_metadata(
    value: dict | None,
) -> dict | None:
    if value is None:
        return None

    cleaned: dict = {}

    for key, item_value in value.items():
        normalized_key = str(key).strip().lower()

        if any(
            fragment in normalized_key
            for fragment in SENSITIVE_METADATA_FRAGMENTS
        ):
            continue

        if isinstance(item_value, dict):
            cleaned[key] = _safe_account_metadata(item_value)
            continue

        if isinstance(item_value, list):
            cleaned[key] = [
                _safe_account_metadata(item)
                if isinstance(item, dict)
                else item
                for item in item_value
            ]
            continue

        cleaned[key] = item_value

    return cleaned


def _email_account_read(account) -> EmailAccountRead:
    account = _with_utc_datetimes(account)

    return EmailAccountRead(
        id=account.id,
        user_id=account.user_id,
        provider=account.provider,
        email_address=account.email_address,
        display_name=account.display_name,
        status=account.status,
        last_synced_at=account.last_synced_at,
        created_at=account.created_at,
        updated_at=account.updated_at,
        archived_at=account.archived_at,
        sync_metadata=_safe_account_metadata(account.sync_metadata),
        provider_metadata=_safe_account_metadata(account.provider_metadata),
    )


def _email_account_reads(accounts) -> list[EmailAccountRead]:
    return [_email_account_read(account) for account in accounts]


def _build_email_sync_response(result) -> EmailSyncResponse:
    return EmailSyncResponse(
        email_account_id=result.email_account_id,
        user_id=result.user_id,
        started_at=result.started_at,
        finished_at=result.finished_at,
        total_messages=result.total_messages,
        inserted_count=result.inserted_count,
        updated_count=result.updated_count,
        skipped_count=result.skipped_count,
        failed_count=result.failed_count,
        deleted_count=result.deleted_count,
        page_count=result.page_count,
        retry_count=result.retry_count,
        next_page_token=result.next_page_token,
        has_more_pages=result.next_page_token is not None,
        completed_successfully=result.completed_successfully,
        failures=[
            EmailSyncFailureRead(
                external_message_id=failure.external_message_id,
                error_message=failure.error_message,
            )
            for failure in result.failed_messages
        ],
    )


@router.get(
    "/accounts/gmail/connect",
    response_model=GmailOAuthConnectResponse,
)
def connect_gmail_account(
    login_hint: str | None = None,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> GmailOAuthConnectResponse:
    oauth_service = GmailOAuthService(db=db)

    try:
        result = oauth_service.build_authorization_url(
            user_id=user_id,
            login_hint=login_hint,
        )

        return GmailOAuthConnectResponse(
            authorization_url=result.authorization_url,
            state=result.state,
            expires_in_seconds=result.expires_in_seconds,
        )

    except GmailOAuthConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error


@router.get(
    "/accounts/gmail/callback",
    response_model=GmailOAuthCallbackResponse,
)
def gmail_oauth_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db),
) -> GmailOAuthCallbackResponse:
    oauth_service = GmailOAuthService(db=db)

    try:
        result = oauth_service.handle_callback(
            code=code,
            state=state,
        )

        return GmailOAuthCallbackResponse(
            email_account_id=result.account.id,
            email_address=result.account.email_address,
            token_persisted=result.token_persisted,
        )

    except GmailOAuthStateError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except GmailOAuthConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except (
        GmailOAuthTokenExchangeError,
        GmailOAuthUserInfoError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except GmailOAuthTokenStorageError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    except GmailOAuthError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "/accounts/{email_account_id}/gmail/disconnect",
    response_model=GmailOAuthDisconnectResponse,
)
def disconnect_gmail_account(
    email_account_id: int,
    request: GmailOAuthDisconnectRequest | None = None,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> GmailOAuthDisconnectResponse:
    disconnect_request = request or GmailOAuthDisconnectRequest()
    oauth_service = GmailOAuthService(db=db)

    try:
        result = oauth_service.disconnect_account(
            email_account_id=email_account_id,
            user_id=user_id,
            revoke_remote=disconnect_request.revoke_remote,
            delete_synced_messages=(
                disconnect_request.delete_synced_messages
            ),
        )

        return GmailOAuthDisconnectResponse(
            email_account_id=result.account.id,
            email_address=result.account.email_address,
            account_status=result.account.status,
            remote_revoked=result.remote_revoked,
            local_tokens_deleted=result.local_tokens_deleted,
            deleted_messages_count=result.deleted_messages_count,
            message="Gmail account disconnected successfully.",
        )

    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except GmailOAuthTokenRevokeError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except GmailOAuthTokenStorageError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    except (GmailOAuthError, InvalidEmailStateTransitionError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("/accounts", response_model=list[EmailAccountRead])
def list_email_accounts(
    provider: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[EmailAccountRead]:
    email_service = EmailService(db=db)

    try:
        return _email_account_reads(
            email_service.list_accounts(
                provider=provider,
                status=status_filter,
                include_archived=include_archived,
                limit=limit,
                user_id=user_id,
            )
        )
    except InvalidEmailAccountStatusError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "/accounts",
    response_model=EmailAccountRead,
    status_code=status.HTTP_201_CREATED,
)
def create_email_account(
    request: EmailAccountCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailAccountRead:
    email_service = EmailService(db=db)

    try:
        return _email_account_read(
            email_service.create_account(
                provider=request.provider,
                email_address=request.email_address,
                display_name=request.display_name,
                sync_metadata=request.sync_metadata,
                provider_metadata=request.provider_metadata,
                user_id=user_id,
            )
        )
    except InvalidEmailAccountDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateEmailAccountError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.patch("/accounts/{email_account_id}", response_model=EmailAccountRead)
def update_email_account(
    email_account_id: int,
    request: EmailAccountUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailAccountRead:
    email_service = EmailService(db=db)

    try:
        if request.action == EmailAccountAction.PAUSE:
            return _email_account_read(
                email_service.pause_account(
                    email_account_id=email_account_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailAccountAction.RESUME:
            return _email_account_read(
                email_service.resume_account(
                    email_account_id=email_account_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailAccountAction.DISCONNECT:
            return _email_account_read(
                email_service.disconnect_account(
                    email_account_id=email_account_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailAccountAction.ARCHIVE:
            return _email_account_read(
                email_service.archive_account(
                    email_account_id=email_account_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailAccountAction.RESTORE:
            return _email_account_read(
                email_service.restore_account(
                    email_account_id=email_account_id,
                    user_id=user_id,
                )
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported email account action: {request.action}",
        )

    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidEmailStateTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.post(
    "/accounts/{email_account_id}/sync",
    response_model=EmailSyncResponse,
)
def sync_email_account(
    email_account_id: int,
    request: EmailSyncRequest | None = None,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailSyncResponse:
    sync_request = request or EmailSyncRequest()
    email_service = EmailService(db=db)
    account = email_service.get_account(
        email_account_id=email_account_id,
        user_id=user_id,
    )

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email account not found: {email_account_id}",
        )

    provider_registry = EmailProviderRegistry()

    try:
        provider_client = provider_registry.get_client(account=account)
        sync_service = EmailSyncService(
            db=db,
            email_service=email_service,
        )
        result = sync_service.sync_account(
            email_account_id=email_account_id,
            provider_client=provider_client,
            user_id=user_id,
            since=None if sync_request.force_full_sync else sync_request.since,
            page_size=sync_request.page_size,
            max_pages=sync_request.max_pages,
            max_retries=sync_request.max_retries,
            force_full_sync=sync_request.force_full_sync,
        )

        return _build_email_sync_response(result)

    except EmailSyncAccountNotReadyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except EmailProviderUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except UnsupportedEmailProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except EmailProviderSyncError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error


@router.get("/stats", response_model=EmailStatsRead)
def get_email_stats(
    email_account_id: int | None = Query(default=None, gt=0),
    today_start: datetime | None = None,
    today_end: datetime | None = None,
    high_priority_min_score: int = Query(default=7, ge=0, le=10),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailStatsRead:
    email_service = EmailService(db=db)

    try:
        return EmailStatsRead(
            **email_service.get_email_stats(
                email_account_id=email_account_id,
                today_start=today_start,
                today_end=today_end,
                high_priority_min_score=high_priority_min_score,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.get("/messages", response_model=list[EmailMessageRead])
def list_email_messages(
    email_account_id: int | None = Query(default=None, gt=0),
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    min_importance_score: int | None = Query(default=None, ge=0, le=10),
    sender_email: str | None = None,
    received_after: datetime | None = None,
    received_before: datetime | None = None,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[EmailMessageRead]:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.list_messages(
                email_account_id=email_account_id,
                category=category,
                status=status_filter,
                min_importance_score=min_importance_score,
                sender_email=sender_email,
                received_after=received_after,
                received_before=received_before,
                include_archived=include_archived,
                limit=limit,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidEmailMessageCategoryError,
        InvalidEmailMessageStatusError,
        InvalidEmailMessageDataError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("/messages/search", response_model=list[EmailMessageRead])
def search_email_messages(
    query: str = Query(min_length=1, max_length=500),
    email_account_id: int | None = Query(default=None, gt=0),
    categories: list[str] | None = Query(default=None),
    min_importance_score: int | None = Query(default=None, ge=0, le=10),
    received_after: datetime | None = None,
    received_before: datetime | None = None,
    include_archived: bool = False,
    limit: int = Query(default=10, ge=1, le=50),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[EmailMessageRead]:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.search_messages(
                query_text=query,
                email_account_id=email_account_id,
                categories=categories,
                min_importance_score=min_importance_score,
                received_after=received_after,
                received_before=received_before,
                include_archived=include_archived,
                limit=limit,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidEmailMessageCategoryError,
        InvalidEmailMessageDataError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("/messages/daily-briefing", response_model=list[EmailMessageRead])
def list_daily_briefing_email_messages(
    received_after: datetime | None = None,
    received_before: datetime | None = None,
    limit: int = Query(default=10, ge=1, le=50),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[EmailMessageRead]:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.list_daily_briefing_messages(
                received_after=received_after,
                received_before=received_before,
                limit=limit,
                user_id=user_id,
            )
        )
    except InvalidEmailMessageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("/messages/thread/{thread_id}", response_model=list[EmailMessageRead])
def list_email_thread_messages(
    thread_id: str,
    email_account_id: int | None = Query(default=None, gt=0),
    include_archived: bool = False,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[EmailMessageRead]:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.list_thread_messages(
                thread_id=thread_id,
                email_account_id=email_account_id,
                include_archived=include_archived,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidEmailMessageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "/messages",
    response_model=EmailMessageRead,
    status_code=status.HTTP_201_CREATED,
)
def create_email_message(
    request: EmailMessageCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailMessageRead:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.create_message(
                email_account_id=request.email_account_id,
                external_message_id=request.external_message_id,
                subject=request.subject,
                sender_email=request.sender_email,
                received_at=request.received_at,
                thread_id=request.thread_id,
                sender_name=request.sender_name,
                category=request.category,
                category_confidence=request.category_confidence,
                status=request.status,
                importance_score=request.importance_score,
                importance_reason=request.importance_reason,
                is_action_required=request.is_action_required,
                action_due_at=request.action_due_at,
                summary=request.summary,
                snippet=request.snippet,
                email_url=request.email_url,
                has_attachments=request.has_attachments,
                attachment_count=request.attachment_count,
                provider_labels=request.provider_labels,
                email_metadata=request.email_metadata,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidEmailStateTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except InvalidEmailMessageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateEmailMessageError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.put("/messages", response_model=EmailMessageRead)
def upsert_email_message(
    request: EmailMessageCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailMessageRead:
    email_service = EmailService(db=db)

    try:
        return _with_utc_datetimes(
            email_service.upsert_message(
                email_account_id=request.email_account_id,
                external_message_id=request.external_message_id,
                subject=request.subject,
                sender_email=request.sender_email,
                received_at=request.received_at,
                thread_id=request.thread_id,
                sender_name=request.sender_name,
                category=request.category,
                category_confidence=request.category_confidence,
                status=request.status,
                importance_score=request.importance_score,
                importance_reason=request.importance_reason,
                is_action_required=request.is_action_required,
                action_due_at=request.action_due_at,
                summary=request.summary,
                snippet=request.snippet,
                email_url=request.email_url,
                has_attachments=request.has_attachments,
                attachment_count=request.attachment_count,
                provider_labels=request.provider_labels,
                email_metadata=request.email_metadata,
                user_id=user_id,
            )
        )
    except EmailAccountNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidEmailStateTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except InvalidEmailMessageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.patch("/messages/{email_message_id}", response_model=EmailMessageRead)
def update_email_message(
    email_message_id: int,
    request: EmailMessageUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> EmailMessageRead:
    email_service = EmailService(db=db)

    try:
        if request.action == EmailMessageAction.MARK_READ:
            return _with_utc_datetimes(
                email_service.mark_message_read(
                    email_message_id=email_message_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailMessageAction.MARK_UNREAD:
            return _with_utc_datetimes(
                email_service.mark_message_unread(
                    email_message_id=email_message_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailMessageAction.ARCHIVE:
            return _with_utc_datetimes(
                email_service.archive_message(
                    email_message_id=email_message_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailMessageAction.RESTORE:
            return _with_utc_datetimes(
                email_service.restore_message(
                    email_message_id=email_message_id,
                    user_id=user_id,
                )
            )

        if request.action == EmailMessageAction.MARK_IMPORTANT:
            return _with_utc_datetimes(
                email_service.mark_message_important(
                    email_message_id=email_message_id,
                    importance_reason=request.importance_reason,
                    user_id=user_id,
                )
            )

        if request.action == EmailMessageAction.MARK_OTHER:
            return _with_utc_datetimes(
                email_service.mark_message_other(
                    email_message_id=email_message_id,
                    user_id=user_id,
                )
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported email message action: {request.action}",
        )

    except EmailMessageNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidEmailStateTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except InvalidEmailMessageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
