"""The mail server the wiki sends through, set by a system administrator, and a test mail through it (GLOSSARY
"Wiki-wide setting")."""

from html import escape

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.config import get_settings
from course_work.data_keys import DataKeys
from course_work.deps import get_data_keys, get_db, get_mailer, require_admin
from course_work.models import User
from course_work.schemas import MailSettingsChange, MailSettingsPublic, MailTestOutcome
from course_work.security_events import EventType, Outcome
from course_work.services.mail import Email, Mailer, MailError
from course_work.services.mail_settings import IN_THE_CLEAR_REFUSED, MAIL_SETTINGS, in_the_clear_is_refused

router = APIRouter(prefix="/admin/mail", tags=["admin"])


@router.get("", response_model=MailSettingsPublic)
async def read_mail_settings(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> MailSettingsPublic:
    """The mail server in force; of its password only whether one is set."""
    return await _in_force(session)


@router.put("", response_model=MailSettingsPublic)
async def change_mail_settings(
    payload: MailSettingsChange,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    data_keys: DataKeys = Depends(get_data_keys),
) -> MailSettingsPublic:
    """Sets the mail server, from the next mail sent. The password is set when given, cleared when given as null, and
    kept when left out."""
    # An installation refuses the TLS mode none, but for the mail catcher of a demonstration (ADR-0029).
    if in_the_clear_is_refused(payload.host, payload.port, payload.tls, get_settings()):
        raise HTTPException(status_code=422, detail=IN_THE_CLEAR_REFUSED)
    values = payload.model_dump(exclude={"password"})
    if "password" in payload.model_fields_set:
        values["password"] = payload.password
    await MAIL_SETTINGS.set(session, values, by=current_user, data_keys=data_keys)
    return await _in_force(session)


@router.post("/test-mail", response_model=MailTestOutcome)
async def send_test_mail(
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    mailer: Mailer = Depends(get_mailer),
) -> MailTestOutcome:
    """Sends a test mail to the caller's own address through the mail server in force, and answers whether the server
    took it or the error it gave."""
    wiki = get_settings().app_name
    what = f"This is a test mail from {wiki}, sent to check its mail settings. They work: nothing more needs doing."
    email = Email(
        to=current_user.email,
        subject=f"Test mail from {wiki}",
        text=f"Hello,\n\n{what}\n",
        html=f"<p>Hello,</p><p>{escape(what)}</p>",
    )
    try:
        await mailer.send(email)
        error = None
    except MailError as refused:
        error = str(refused)
    await security_events.record(
        session,
        EventType.test_mail_sent,
        actor=current_user,
        outcome=Outcome.success if error is None else Outcome.failure,
        details={"error": error},
    )
    await session.commit()
    return MailTestOutcome(sent=error is None, error=error)


async def _in_force(session: AsyncSession) -> MailSettingsPublic:
    values = await MAIL_SETTINGS.get(session)
    password_set = values.pop("password")
    return MailSettingsPublic(**values, password_set=password_set)
