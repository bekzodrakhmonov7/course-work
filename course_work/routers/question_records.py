"""A hub's question records, for its hub administrators (FR-21). Each page read and each export is a security event."""

import json
from collections.abc import Callable
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_current_user, get_db, get_hub_access, get_now
from course_work.hub_access import HubAccess
from course_work.models import QuestionEnd, User
from course_work.schemas import QuestionRecordPublic, QuestionRecordsPage
from course_work.security_events import EventType
from course_work.services.hub_question_records import ExportFormat, RecordsPage, as_csv, every_record, records_page

router = APIRouter(prefix="/hubs/{hub_id}/question-records", tags=["question records"])

# The records as an export holds them: the fields of the screen and no more.
_EXPORTED = TypeAdapter(list[QuestionRecordPublic])

_MEDIA_TYPES = {ExportFormat.csv: "text/csv; charset=utf-8", ExportFormat.json: "application/json"}


@router.get("", response_model=QuestionRecordsPage)
async def read_question_records(
    hub_id: UUID,
    end: QuestionEnd | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    page: int = Query(1, ge=1),
    hub_access: HubAccess = Depends(get_hub_access),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> RecordsPage:
    """The hub's records still kept, newest first, 50 a page, filtered by end and by the UTC days from and to, both
    included; archived hub or not, with its embedding model or not."""
    access = await hub_access.read_question_records(hub_id)
    found = await records_page(session, access.hub.id, now=now(), end=end, from_=from_, to=to, page=page)
    await security_events.record(
        session,
        EventType.question_records_viewed,
        actor=user,
        hub=access.hub,
        details={"end": end, "from": from_, "to": to, "page": page},
    )
    await session.commit()
    return found


@router.get("/export")
async def export_question_records(
    hub_id: UUID,
    format_: ExportFormat = Query(alias="format"),
    hub_access: HubAccess = Depends(get_hub_access),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> Response:
    """Every record of the hub still kept, newest first, with the fields of the screen, as a CSV or JSON download;
    archived hub or not, with its embedding model or not."""
    access = await hub_access.read_question_records(hub_id)
    records = _EXPORTED.dump_python(
        _EXPORTED.validate_python(await every_record(session, access.hub.id, now=now()), from_attributes=True),
        mode="json",
    )
    await security_events.record(
        session, EventType.question_records_exported, actor=user, hub=access.hub, details={"format": format_}
    )
    await session.commit()
    content = as_csv(records) if format_ is ExportFormat.csv else json.dumps(records, ensure_ascii=False).encode()
    return Response(
        content=content,
        media_type=_MEDIA_TYPES[format_],
        headers={"Content-Disposition": f'attachment; filename="question-records-{access.hub.id}.{format_.value}"'},
    )
