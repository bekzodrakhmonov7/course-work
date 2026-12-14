from collections.abc import Callable
from email.utils import parseaddr
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    ValidationError,
    WrapValidator,
    computed_field,
    model_validator,
)
from pydantic_core import PydanticCustomError

from course_work import password_rule, rate_limit
from course_work.models import (
    GlobalRole,
    HubMembership,
    HubRole,
    InvitationStatus,
    MailTls,
    ModelPolicy,
    NotFoundReason,
    QuestionEnd,
    SecurityEventObject,
    SecurityEventOutcome,
    SecurityEventType,
    TwoStepSignInRequirement,
    User,
)
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import INSTALLATION_DEFAULT
from course_work.services.ai.providers import Location, Purpose
from course_work.services.attachments import (
    LARGEST_MB_AT_LEAST,
    LARGEST_MB_AT_MOST,
    LARGEST_UNPACKED_MB_AT_LEAST,
    LARGEST_UNPACKED_MB_AT_MOST,
    is_image,
    is_searchable,
)
from course_work.services import assistant_settings as assistant
from course_work.services import usage_limits
from course_work.services import email_links, lockouts
from course_work.services.indexing import IndexStatus
from course_work.services.indexing_settings import (
    DELAY_NOTICE_MINUTES_AT_LEAST,
    DELAY_NOTICE_MINUTES_AT_MOST,
    MOST_WAITING_VERSIONS_AT_LEAST,
    MOST_WAITING_VERSIONS_AT_MOST,
    PASSAGE_OVERLAP_TOKENS_AT_LEAST,
    PASSAGE_OVERLAP_TOKENS_AT_MOST,
    PASSAGE_SIZE_TOKENS_AT_LEAST,
    PASSAGE_SIZE_TOKENS_AT_MOST,
)
from course_work.services import mail_settings
from course_work.services.link_lifetimes import (
    INVITATION_HOURS_AT_LEAST,
    INVITATION_HOURS_AT_MOST,
    RESET_LINK_HOURS_AT_LEAST,
    RESET_LINK_HOURS_AT_MOST,
)
from course_work.services.pages import (
    RESTORABLE_DAYS_AT_LEAST,
    RESTORABLE_DAYS_AT_MOST,
    CurrentPage,
    DeletedPage,
    DeletedTree,
)
from course_work.services.question_records import KEPT_DAYS_AT_LEAST, KEPT_DAYS_AT_MOST
from course_work.services.session_times import (
    IDLE_MINUTES_AT_LEAST,
    IDLE_MINUTES_AT_MOST,
    LIFETIME_HOURS_AT_LEAST,
    LIFETIME_HOURS_AT_MOST,
)
from course_work.services.two_step_sign_in import REMEMBERED_BROWSER_DAYS_AT_LEAST, REMEMBERED_BROWSER_DAYS_AT_MOST


class Schema(BaseModel):
    """What the API takes and gives. A field with a default is still always in what it gives, and its OpenAPI document,
    which the frontend's types are generated from (docs/adr/0025), says so: such a field is optional only in what it
    takes."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


def whole_number(least: int, most: int, what: str) -> Any:
    """A whole number from `least` to `most`, of a wiki-wide setting: anything else, empty or a fraction included, is
    refused with one sentence naming `what` and the bounds."""

    def within(value, handler):
        try:
            return handler(value)
        except ValidationError:
            raise PydanticCustomError(
                "out_of_bounds", f"{what} must be a whole number from {least} to {most}."
            ) from None

    return Annotated[int, Field(strict=True, ge=least, le=most), WrapValidator(within)]


def refused_as(kind: Any, sentence: str) -> Any:
    """`kind`, a value of a wiki-wide setting: anything else is refused with `sentence`, which names the bounds."""

    def within(value, handler):
        try:
            return handler(value)
        except ValidationError:
            raise PydanticCustomError("out_of_bounds", sentence) from None

    return Annotated[kind, WrapValidator(within)]


def _sender_address(value: str) -> str:
    """An address mail can come from, with a name or without: "Wiki <wiki@example.com>"; one header line."""
    _, address = parseaddr(value)
    local, at, domain = address.rpartition("@")
    if not (at and local and domain) or any(c in value for c in "\r\n"):
        raise ValueError("not a sender address")
    return value


class SessionOpened(Schema):
    """What opening a session answers with. The session itself is in a cookie scripts cannot read (docs/adr/0020)."""

    # The session is a set-up session: nothing but setting up an authenticator is open to it.
    set_up_due: bool


class SignInAnswer(SessionOpened):
    """What a sign-in answers with: the kind of session it opened, and what the second step left behind."""

    # Set when the sign-in used a recovery code: how many of the user's are left.
    recovery_codes_left: int | None = None
    # Set when the sign-in asked to remember the browser and did: what the browser keeps and sends at later sign-ins.
    remembered_browser_token: str | None = None


class PasswordChange(Schema):
    """A user's change of their own password. It names no user: the session says whose it is."""

    current_password: str
    # Whether the new password may be set is the password rule's decision, made in the route.
    new_password: str


class AuthenticatorSetUpBegin(Schema):
    """What begins setting up an authenticator: the signed-in user's password. A set-up session sends none."""

    password: str | None = None


class AuthenticatorSetUp(Schema):
    """What the user's authenticator app needs: the secret, and the same as the address a QR code carries."""

    model_config = ConfigDict(from_attributes=True)

    secret: str
    otpauth_uri: str


class AuthenticatorCode(Schema):
    """The first code from the authenticator, which completes its set-up."""

    code: str


class RecoveryCodes(Schema):
    """A user's new set of recovery codes. This answer is the only time the wiki shows them."""

    recovery_codes: list[str]


class AuthenticatorSetUpCompleted(RecoveryCodes):
    """What completing set-up answers with: the recovery codes. A set-up session is replaced by an ordinary one, in a
    new cookie."""


class PasswordAndCode(Schema):
    """What an action on one's own authenticator asks: the signed-in user's password and a code from the authenticator."""

    password: str
    code: str


class PasswordResetRequest(Schema):
    """What the "forgot password" form sends."""

    email: EmailStr


class UnlockLinkRequest(Schema):
    """What the "Email me a link" button sends: the address as it was typed to sign in, whatever it is."""

    email: str


class UnlockLinkUse(Schema):
    """What the page an unlock link opens sends: the token from the link."""

    token: str


class PasswordResetConfirm(Schema):
    """What the person who opened a reset link sends: the token from the link and the password they chose."""

    token: str
    # Whether the password may be set is the password rule's decision.
    password: str


class UserAdminUpdate(Schema):
    full_name: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    role: GlobalRole | None = None


class UserPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None
    is_active: bool
    role: GlobalRole
    created_at: datetime
    # Whether the user signs in with a code from an authenticator after the password.
    has_authenticator: bool


class Me(UserPublic):
    """The signed-in user as "who am I" shows them: the user, and what their session and the wiki ask of them."""

    # The session is a set-up session: nothing but setting up an authenticator is open to it.
    set_up_due: bool
    # The two-step sign-in requirement is `required`: nobody may turn their authenticator off.
    two_step_sign_in_required: bool
    # The period of restoring in force: for how many days a page deleted now can be restored.
    restorable_days: int


class TwoStepSignInSettingsPublic(Schema):
    """The wiki-wide settings of two-step sign-in, as system administrators read and change them."""

    requirement: TwoStepSignInRequirement
    # For how many days a browser is remembered; null while remembering is switched off.
    remembered_browser_days: int | None


class TwoStepSignInSettingsChange(Schema):
    """What a system administrator changes of the settings of two-step sign-in. What is left out stays as it is."""

    requirement: TwoStepSignInRequirement | None = None
    # 1 to 30 whole days, or null to switch remembering off.
    remembered_browser_days: int | None = Field(
        None, strict=True, ge=REMEMBERED_BROWSER_DAYS_AT_LEAST, le=REMEMBERED_BROWSER_DAYS_AT_MOST
    )


class PeriodOfRestoringPublic(Schema):
    """The period of restoring, as system administrators read and set it: 1 to 365 whole days, never empty."""

    restorable_days: whole_number(
        RESTORABLE_DAYS_AT_LEAST, RESTORABLE_DAYS_AT_MOST, "The days a deleted page can be restored"
    )


class QuestionRecordsPeriodPublic(Schema):
    """For how many days a question record is kept, as system administrators read and set it: 1 to 3650 whole days."""

    kept_days: whole_number(KEPT_DAYS_AT_LEAST, KEPT_DAYS_AT_MOST, "The days a question record is kept")


class LinkLifetimesPublic(Schema):
    """How long an emailed link works, as system administrators read and set them: an invitation link 1 to 720 whole
    hours, a reset link 1 to 24."""

    invitation_hours: whole_number(
        INVITATION_HOURS_AT_LEAST, INVITATION_HOURS_AT_MOST, "The hours an invitation link works"
    )
    reset_link_hours: whole_number(RESET_LINK_HOURS_AT_LEAST, RESET_LINK_HOURS_AT_MOST, "The hours a reset link works")


class SessionTimesPublic(Schema):
    """How long a session lasts, as system administrators read and set them: idle 1 to 1440 whole minutes, at most 1 to
    168 whole hours (7 days)."""

    idle_minutes: whole_number(IDLE_MINUTES_AT_LEAST, IDLE_MINUTES_AT_MOST, "The minutes a session lasts unused")
    lifetime_hours: whole_number(LIFETIME_HOURS_AT_LEAST, LIFETIME_HOURS_AT_MOST, "The hours a session lasts")


class AttachmentLimitsPublic(Schema):
    """The sizes no attachment uploaded from now on may exceed, as system administrators read and set them: the largest
    attachment 1 to 1024 whole MB, the largest an Office file may unpack to 1 to 4096."""

    largest_attachment_mb: whole_number(LARGEST_MB_AT_LEAST, LARGEST_MB_AT_MOST, "The MB an attachment may have")
    largest_unpacked_attachment_mb: whole_number(
        LARGEST_UNPACKED_MB_AT_LEAST, LARGEST_UNPACKED_MB_AT_MOST, "The MB an Office file may unpack to"
    )


class IndexingSettingsPublic(Schema):
    """How indexing is tuned, as system administrators read and set it: after how many minutes a delayed version is
    noticed (1 to 1440), how many versions of a hub may wait (1 to 10000), and the passage size (100 to 1000 tokens) and
    overlap (0 to 500 tokens, smaller than the size)."""

    delay_notice_minutes: whole_number(
        DELAY_NOTICE_MINUTES_AT_LEAST, DELAY_NOTICE_MINUTES_AT_MOST, "The minutes before a delay is noticed"
    )
    most_waiting_versions: whole_number(
        MOST_WAITING_VERSIONS_AT_LEAST, MOST_WAITING_VERSIONS_AT_MOST, "The versions a hub may have waiting"
    )
    passage_size_tokens: whole_number(
        PASSAGE_SIZE_TOKENS_AT_LEAST, PASSAGE_SIZE_TOKENS_AT_MOST, "The tokens of a passage"
    )
    passage_overlap_tokens: whole_number(
        PASSAGE_OVERLAP_TOKENS_AT_LEAST, PASSAGE_OVERLAP_TOKENS_AT_MOST, "The tokens of the overlap"
    )

    @model_validator(mode="after")
    def _overlap_smaller_than_size(self) -> "IndexingSettingsPublic":
        if self.passage_overlap_tokens >= self.passage_size_tokens:
            raise PydanticCustomError("overlap_too_large", "The overlap must be smaller than the passage size.")
        return self

class AssistantSettingsPublic(Schema):
    """What the assistant is given and waits for, as system administrators read and set them; each within its
    bounds."""

    chat_exchanges_sent: whole_number(
        assistant.CHAT_EXCHANGES_SENT_AT_LEAST, assistant.CHAT_EXCHANGES_SENT_AT_MOST, "The exchanges sent with a question"
    )
    sentences_given: whole_number(
        assistant.SENTENCES_GIVEN_AT_LEAST, assistant.SENTENCES_GIVEN_AT_MOST, "The sentences given"
    )
    neighbours_each_side: whole_number(
        assistant.NEIGHBOURS_EACH_SIDE_AT_LEAST, assistant.NEIGHBOURS_EACH_SIDE_AT_MOST, "The neighbours to each side"
    )
    prompt_max_tokens: whole_number(
        assistant.PROMPT_MAX_TOKENS_AT_LEAST, assistant.PROMPT_MAX_TOKENS_AT_MOST, "The prompt's token budget"
    )
    question_max_chars: whole_number(
        assistant.QUESTION_MAX_CHARS_AT_LEAST, assistant.QUESTION_MAX_CHARS_AT_MOST, "The longest question allowed"
    )
    answer_first_token_wait_seconds: whole_number(
        assistant.ANSWER_FIRST_TOKEN_WAIT_SECONDS_AT_LEAST,
        assistant.ANSWER_FIRST_TOKEN_WAIT_SECONDS_AT_MOST,
        "The wait for the first token",
    )
    answer_between_tokens_wait_seconds: whole_number(
        assistant.ANSWER_BETWEEN_TOKENS_WAIT_SECONDS_AT_LEAST,
        assistant.ANSWER_BETWEEN_TOKENS_WAIT_SECONDS_AT_MOST,
        "The wait between tokens",
    )


class UsageLimitsPublic(Schema):
    """How much the assistant may be used, as system administrators read and set them; each within its bounds."""

    questions_per_minute: whole_number(
        usage_limits.QUESTIONS_PER_MINUTE_AT_LEAST, usage_limits.QUESTIONS_PER_MINUTE_AT_MOST, "The questions per minute"
    )
    user_daily_tokens: whole_number(
        usage_limits.USER_DAILY_TOKENS_AT_LEAST, usage_limits.USER_DAILY_TOKENS_AT_MOST, "A person's daily tokens"
    )
    hub_daily_tokens: whole_number(
        usage_limits.HUB_DAILY_TOKENS_AT_LEAST, usage_limits.HUB_DAILY_TOKENS_AT_MOST, "A hub's daily tokens"
    )


_TEXT = Annotated[str, StringConstraints(strict=True)]


class MailSettingsPublic(Schema):
    """The mail server the wiki sends through, as system administrators read it: never the password, only whether one
    is set."""

    host: str
    port: int
    tls: MailTls
    username: str | None
    password_set: bool
    timeout_seconds: int
    sender: str


class MailSettingsChange(Schema):
    """A change of the mail settings: every one but the password, which is given to set it, given as null to clear it,
    and left out to keep it."""

    host: refused_as(
        Annotated[_TEXT, StringConstraints(min_length=1, max_length=mail_settings.HOST_LENGTH_AT_MOST)],
        f"The mail server's host must be from 1 to {mail_settings.HOST_LENGTH_AT_MOST} characters.",
    )
    port: whole_number(mail_settings.PORT_AT_LEAST, mail_settings.PORT_AT_MOST, "The mail server's port")
    tls: refused_as(MailTls, "The TLS mode must be one of none, starttls or tls.")
    username: refused_as(
        Annotated[_TEXT, StringConstraints(min_length=1, max_length=mail_settings.USERNAME_LENGTH_AT_MOST)] | None,
        f"The user name must be from 1 to {mail_settings.USERNAME_LENGTH_AT_MOST} characters, or none.",
    )
    password: refused_as(
        Annotated[_TEXT, StringConstraints(min_length=1, max_length=mail_settings.PASSWORD_LENGTH_AT_MOST)] | None,
        f"The password must be from 1 to {mail_settings.PASSWORD_LENGTH_AT_MOST} characters; clear it to send "
        "without one.",
    ) = None
    timeout_seconds: whole_number(
        mail_settings.TIMEOUT_SECONDS_AT_LEAST,
        mail_settings.TIMEOUT_SECONDS_AT_MOST,
        "The seconds the mail server is waited for",
    )
    sender: refused_as(
        Annotated[
            _TEXT,
            StringConstraints(min_length=3, max_length=mail_settings.SENDER_LENGTH_AT_MOST),
            AfterValidator(_sender_address),
        ],
        "The sender address must be an email address, as in Wiki <wiki@example.com>.",
    )


class MailTestOutcome(Schema):
    """Whether the mail server took the test mail, and if not, the error it gave."""

    sent: bool
    error: str | None


class InvitationCreate(Schema):
    email: EmailStr
    role: GlobalRole = GlobalRole.user


class InvitationPublic(Schema):
    """An invitation as the API shows it: never the link, its token or the token's hash."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    role: GlobalRole
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime


class InvitationListed(InvitationPublic):
    """An invitation in the list system administrators manage: pending, and possibly expired."""

    # Past its expiry. Not a status: an expired invitation is still pending and can be sent again.
    expired: bool
    # Whoever sent it last. They may since have been deactivated or lost the global role.
    invited_by: "UserBrief | None"


class InvitationAccept(Schema):
    """What the invited person sends: the token from the link, their name and the password they chose."""

    token: str
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    # Whether the password may be set is the password rule's decision.
    password: str


class UserBrief(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None


class HubCreate(Schema):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    # The user who becomes the hub's first hub administrator; may be the creator.
    hub_administrator_id: UUID
    # The hub's model policy and embedding model, which nothing changes afterwards (docs/adr/0017). The embedding
    # model is a registered one the policy permits; left out, the installation's default.
    policy: ModelPolicy = ModelPolicy.local_only
    embedding_model: "ModelChoice | None" = None


class HubPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    # When the hub was archived; null for a hub that is not archived.
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class HubRead(HubPublic):
    """A hub as a member reads it: with whether it is without its embedding model and its model policy, which every
    member is shown (FR-18)."""

    without_embedding_model: bool
    policy: ModelPolicy


class ModelChoice(Schema):
    """A registered model as a hub names it: its provider's name and its own."""

    provider: str
    name: str


class RegisteredModel(ModelChoice):
    purpose: Purpose
    location: Location


class AnsweringModel(ModelChoice):
    """A hub's answering model, named as the model in use: whether the hub follows the installation's default, which
    a change of the configuration's default then changes, or chose it by name, which stays."""

    installation_default: bool


class HubModels(Schema):
    """A hub's model policy and models, as its hub administrator reads them (FR-18)."""

    policy: ModelPolicy
    answering_model: AnsweringModel
    # The installation's default answering model now, which a hub following the default answers by.
    default_answering_model: ModelChoice
    embedding_model: ModelChoice
    # The registered models the hub may choose among under its policy.
    models: list[RegisteredModel]


class HubModelsChange(Schema):
    """What a hub administrator changes of the hub's models: its answering model only; left out, it stays.

    The policy and the embedding model are set when the hub is created and never changed (docs/adr/0017), and the
    scan is made by the answering model: either of them, or anything else, is refused.
    """

    model_config = ConfigDict(extra="forbid")

    # "installation_default" follows the installation's default; a model by name stays, the default's too.
    answering_model: ModelChoice | Literal[INSTALLATION_DEFAULT] | None = None


class HubsByUse(Schema):
    """How many hubs answer by a provider and how many are indexed by it: counts only, no hub (ADR 0008)."""

    answering: int
    embedding: int

    @classmethod
    def of(cls, counts: dict[Use, int]) -> Self:
        return cls(**{use.value: count for use, count in counts.items()})


class ProviderModelPublic(Schema):
    """A registered model: an embedding model's dimensions, the reranking or checking model's limit, and its marks."""

    name: str
    purpose: Purpose
    dimensions: int | None
    default: bool
    limit: float | None
    takes_no_temperature: bool
    no_thinking: bool


class ProviderPublic(Schema):
    """A registered provider as system administrators see it: whether it has an access key, never the key."""

    name: str
    kind: str
    address: str | None
    location: Location
    access_key_set: bool
    models: list[ProviderModelPublic]
    switched_on: bool
    hubs: HubsByUse


class ProviderRegistration(Schema):
    """A provider to register: its kind and location never change afterwards. The access key is never given back."""

    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(max_length=40)
    address: str | None = Field(default=None, max_length=500)
    location: Location
    access_key: str | None = None


class ProviderChange(Schema):
    """A change of a provider's address, access key, or both; what is left out stays. A null access key removes it.
    A kind or location is refused, whatever it names."""

    address: str | None = Field(default=None, max_length=500)
    access_key: str | None = None
    kind: str | None = None
    location: str | None = None


class ModelRegistration(Schema):
    """A model to add to a provider: an embedding model with its dimensions, an answering model with its marks."""

    name: str = Field(min_length=1, max_length=200)
    purpose: Purpose
    dimensions: int | None = None
    takes_no_temperature: bool = False
    no_thinking: bool = False


class ModelSaved(Schema):
    """The provider a model was added to, and a warning when the provider does not serve the model or could not be
    asked; it was saved all the same."""

    provider: ProviderPublic
    warning: str | None


def _limit_from_0_to_1(value, handler):
    try:
        return handler(value)
    except ValidationError:
        raise PydanticCustomError("out_of_bounds", "The limit must be a number from 0 to 1.") from None


class LimitChange(Schema):
    """The relevance limit or the checking limit as a system administrator sets it: a number from 0 to 1, and nothing
    else of the reranking or checking model, which are the operator's."""

    model_config = ConfigDict(extra="forbid")

    limit: Annotated[float, Field(strict=True, ge=0, le=1), WrapValidator(_limit_from_0_to_1)]


class HubDirectoryEntry(Schema):
    """A hub as the hub directory shows it to system administrators: no content, no members."""

    id: UUID
    name: str
    description: str | None
    has_active_hub_administrator: bool
    # When the hub was archived; null for a hub that is not archived.
    archived_at: datetime | None
    # The name of the system administrator who archived it, their email address when they have no name;
    # null for a hub that is not archived, or when that user is gone.
    archived_by_name: str | None
    # Its model policy and embedding model, set when it was created.
    policy: ModelPolicy
    embedding_model: ModelChoice


class HubAdministratorNomination(Schema):
    """The user a system administrator names hub administrator of a hub without an active one."""

    user_id: UUID


class HubMembershipAssign(Schema):
    """A hub role for one user, named by `user_id` or by their exact email address: one of the two."""

    user_id: UUID | None = None
    email: str | None = Field(default=None, max_length=320)
    role: HubRole

    @model_validator(mode="after")
    def _names_one_user(self) -> Self:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Name the user by user_id or by email, not both.")
        return self


class HubMembershipPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    user_id: UUID
    role: HubRole
    # Who gave the present hub role, which they gave at `updated_at`; None when not known.
    granted_by: UUID | None
    created_at: datetime
    updated_at: datetime


class HubMemberPublic(HubMembershipPublic):
    """A member as the hub's list of members shows them to a hub administrator: the membership and whose it is."""

    email: EmailStr
    full_name: str | None

    @classmethod
    def of(cls, membership: HubMembership, user: User) -> Self:
        return cls(
            **HubMembershipPublic.model_validate(membership).model_dump(),
            email=user.email,
            full_name=user.full_name,
        )


class PageCreate(Schema):
    title: str = Field(min_length=1, max_length=255)
    content: str = ""
    parent_id: UUID | None = None


class PageUpdate(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = None
    parent_id: UUID | None = None


class FragmentPublic(Schema):
    """Text the content scan matched, with the passage it stood in."""

    model_config = ConfigDict(from_attributes=True)

    fragment: str
    passage: str


class IndexStatusPublic(Schema):
    """How far a version has come on its way to being answerable; served to editors and hub administrators only."""

    model_config = ConfigDict(from_attributes=True)

    state: IndexStatus
    # The version it is the index status of, which trying it again names.
    version_id: UUID
    # When the version was saved.
    saved_at: datetime
    # Why it failed, in words its editor can act on; null unless failed.
    reason: str | None = None
    # Queued or indexing after an attempt that did not succeed: the wiki keeps trying.
    delayed: bool = False
    # When it is tried again; null unless delayed and queued.
    next_attempt_at: datetime | None = None
    # What the content scan matched; empty unless held.
    fragments: list[FragmentPublic] = Field(default_factory=list)
    # The note of the hub administrator who rejected it; null unless rejected.
    note: str | None = None


class RejectionPublic(Schema):
    """A version of a page that a hub administrator rejected after the version an editor is served."""

    version_number: int
    note: str | None


class HeldVersionRejection(Schema):
    """What a hub administrator rejecting a held version sends: a short note to its editor, if they wish."""

    note: str | None = Field(default=None, max_length=500)


class PagePublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hub_id: UUID
    parent_id: UUID | None
    title: str
    content: str
    created_by_id: UUID | None
    updated_by_id: UUID | None
    created_by: UserBrief | None = None
    updated_by: UserBrief | None = None
    created_at: datetime
    updated_at: datetime
    attachments: list["AttachmentPublic"] = Field(default_factory=list)
    # The number of the version served. To editors and hub administrators that is the newest version,
    # and `current_version_number` is the one answers come from (None while there is none).
    latest_version_number: int | None = None
    current_version_number: int | None = None
    # Of the newest version, for editors and hub administrators; null for a viewer.
    index_status: IndexStatusPublic | None = None
    # For editors and hub administrators, while the page's last version was rejected: they are served, and edit
    # from, the last version not rejected. Null otherwise, and for a viewer.
    rejection: RejectionPublic | None = None

    @classmethod
    def of_current(cls, current: CurrentPage) -> Self:
        """The page as a viewer is served it: its current version, saved when and by whom it was, and nothing of a
        newer one."""
        version = current.version
        return cls.model_validate(current.page).model_copy(
            update={
                "content": version.content,
                "updated_at": version.created_at,
                "updated_by_id": version.created_by_id,
                "updated_by": UserBrief.model_validate(version.created_by) if version.created_by else None,
                "latest_version_number": version.version_number,
                "parent_id": None if current.top_level else current.page.parent_id,
            }
        )


class DeletedPagePublic(Schema):
    """A deleted page as the list of deleted pages shows it."""

    id: UUID
    title: str
    # How many pages under it would come back with it.
    pages_under: int
    # Who deleted it; null when that user is gone.
    deleted_by: UserBrief | None
    deleted_at: datetime
    # Until when it can be restored.
    restorable_until: datetime
    # Whether its parent is deleted too: restoring it then puts it at the top of the hub.
    parent_is_deleted: bool
    # The title of the page it was deleted with, when it went with a page above it.
    deleted_with: str | None

    @classmethod
    def of(cls, deleted: DeletedPage) -> Self:
        deletion = deleted.deletion
        return cls(
            id=deleted.page.id,
            title=deleted.page.title,
            pages_under=deleted.pages_under,
            deleted_by=UserBrief.model_validate(deletion.deleted_by) if deletion.deleted_by else None,
            deleted_at=deletion.deleted_at,
            restorable_until=deletion.restorable_until,
            parent_is_deleted=deleted.parent_is_deleted,
            deleted_with=deleted.deleted_with.title if deleted.deleted_with else None,
        )


class PageVersionPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    version_number: int
    title: str
    content: str
    created_by_id: UUID | None
    created_by: UserBrief | None = None
    is_latest: bool
    created_at: datetime
    # For editors and hub administrators; null for a viewer.
    index_status: IndexStatusPublic | None = None


class AttachmentPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    filename: str
    content_type: str
    file_size: int
    created_by_id: UUID | None
    created_at: datetime
    updated_at: datetime
    # Its type and size are those of its current version, or of its newest while none is current.
    # How many attachment versions it has (for a viewer, those that have been current), and the
    # number of the one answers come from; null until a version is current.
    version_count: int
    current_version_number: int | None
    # Of the newest version, for editors and hub administrators; null for a viewer.
    index_status: IndexStatusPublic | None = None

    @computed_field  # type: ignore[misc]
    @property
    def is_image(self) -> bool:
        return is_image(self.content_type)

    # Whether its attachment type gives passages; follows from the type, nothing is stored for it.
    @computed_field  # type: ignore[misc]
    @property
    def is_searchable(self) -> bool:
        return is_searchable(self.content_type)


class AttachmentVersionPublic(Schema):
    """One attachment version, as the list of an attachment's versions shows it."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_number: int
    file_size: int
    # The uploader's name, their email address when they have no name; null when that user is gone.
    uploaded_by_name: str | None
    created_at: datetime
    # Whether it is the version answers come from.
    is_current: bool
    # For editors and hub administrators; null for a viewer.
    index_status: IndexStatusPublic | None = None


class NeedsAttentionEntry(Schema):
    """A failed or held version on the hub's "needs attention" list, as its hub administrators are served it."""

    model_config = ConfigDict(from_attributes=True)

    page_id: UUID
    page_title: str
    # The attachment the version is of; null for a page version.
    attachment_id: UUID | None
    attachment_name: str | None
    # Of the page version or the attachment version: what taking it off the list names.
    version_id: UUID
    version_number: int
    # Null when that user is gone.
    saved_by: UserBrief | None
    saved_at: datetime
    state: Literal[IndexStatus.failed, IndexStatus.held]
    # Why it failed, in words its editor can act on; null for a held version.
    reason: str | None
    # What the content scan matched, each with the passage it stood in; empty for a failed version.
    fragments: list[FragmentPublic]


class GapPublic(Schema):
    """A gap of the hub's gap report, as its editors and hub administrators are served it: never who asked nor the
    time of day."""

    model_config = ConfigDict(from_attributes=True)

    question: str
    times_asked: int
    last_asked_on: date
    reason: NotFoundReason


class FoundPassagePublic(Schema):
    """A passage a question record found: its id and position, its page or attachment, its title now, its version and
    its scores."""

    model_config = ConfigDict(from_attributes=True)

    passage_id: UUID | None
    position: int | None
    page_id: UUID | None
    attachment_id: UUID | None
    title: str | None
    version_id: UUID
    version_number: int | None
    distance: float | None
    meaning_place: int | None
    word_place: int | None


class RecordedQuote(Schema):
    """A quote a question record keeps: its quote number, its text word for word and the version it came from."""

    number: int
    text: str
    version_id: UUID | None
    page_id: UUID
    attachment_id: UUID | None


class RemovedSentence(Schema):
    """A sentence of an answer a question record keeps as removed: its text without its quote numbers, the quotes it
    named, why it was removed ("number": the number rule; "checking": the checking model; "unchecked": the checking
    model could not be reached) and the checking model's entailment probability, None but for "checking"."""

    text: str
    quote_numbers: list[int]
    reason: Literal["number", "checking", "unchecked"]
    probability: float | None


class QuestionRecordPublic(Schema):
    """A question record as a hub administrator is served it: the day it was asked, never the time of day, who asked
    nor the chat session."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    asked_on: date
    question: str
    answer: str
    end: QuestionEnd
    reason: NotFoundReason | None
    prompt_version: int | None
    provider: str | None
    location: Location | None
    model: str | None
    search_ms: int | None
    first_words_ms: int | None
    total_ms: int
    tokens_in: int | None
    tokens_out: int | None
    found: list[FoundPassagePublic]
    named: list[int]
    invented: list[int]
    # None before answers were built from quotes.
    quotes: list[RecordedQuote] | None
    # None before sentences were removed.
    removed: list[RemovedSentence] | None
    reranking_scores: list[float] | None
    reranking_model: str | None
    checking_model: str | None
    from_memory: bool
    # Whether the answer was cut at the most tokens its answering model is asked for.
    answer_cut: bool


class QuestionRecordsPage(Schema):
    """A page of a hub's question records, newest first; `pages` is 0 when there are none."""

    model_config = ConfigDict(from_attributes=True)

    records: list[QuestionRecordPublic]
    page: int
    pages: int
    total: int


class DeletedPageInTree(Schema):
    """A page under a deleted page that would come back with it, as reading the deleted page shows it."""

    id: UUID
    title: str
    # Whether the caller may restore it, and so open it; it comes back with the page above it either way.
    may_restore: bool
    child_pages: list["DeletedPageInTree"]

    @classmethod
    def of(cls, tree: DeletedTree, may_restore: Callable[[DeletedPage], bool]) -> Self:
        return cls(
            id=tree.deleted.page.id,
            title=tree.deleted.page.title,
            may_restore=may_restore(tree.deleted),
            child_pages=[cls.of(child, may_restore) for child in tree.child_pages],
        )


class DeletedPageRead(DeletedPagePublic):
    """A deleted page as it is read before restoring it: as it was when it was deleted. No version history."""

    content: str
    attachments: list[AttachmentPublic]
    # The pages under it that would come back with it, as a tree.
    child_pages: list[DeletedPageInTree]

    @classmethod
    def of_tree(cls, tree: DeletedTree, may_restore: Callable[[DeletedPage], bool]) -> Self:
        page = tree.deleted.page
        return cls(
            **DeletedPagePublic.of(tree.deleted).model_dump(),
            content=page.content,
            # Newest first, as the list of a page's attachments.
            attachments=[
                AttachmentPublic.model_validate(a) for a in sorted(page.attachments, key=lambda a: a.created_at, reverse=True)
            ],
            child_pages=[DeletedPageInTree.of(child, may_restore) for child in tree.child_pages],
        )


class MyHubRoleResponse(Schema):
    role: HubRole


class ChatSessionCreate(Schema):
    title: str | None = Field(default=None, max_length=255)
    hub_id: UUID


class ChatSessionRename(Schema):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class ChatSessionPublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    hub_id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(Schema):
    # Its longest is the wiki-wide `question_max_chars`, refused by the chat with its own sentence.
    content: str = Field(min_length=1)


class ChatLimits(Schema):
    """What the question box keeps to: the longest question, in characters."""

    question_max_chars: int


class ChatSource(Schema):
    chunk_id: UUID
    page_id: UUID
    hub_id: UUID
    chunk_index: int
    source_type: str
    attachment_id: UUID | None = None
    content: str = Field(max_length=2000)
    title: str = "Unknown"
    # The passage's number in the prompt, which the answer names it by; None in answers stored before.
    number: int | None = None
    # The page or attachment version the passage came from, and its number; None in sources stored before.
    version_id: UUID | None = None
    version: int | None = None


def attachment_of(source_type: str, attachment_id: UUID | None) -> UUID | None:
    """The attachment a source or passage came from; None when it came from its page's text."""
    return attachment_id if source_type == "attachment" else None


class ServedSource(ChatSource):
    """A source as it is served: its state is worked out at that moment, never stored."""

    # Whether a newer version of its page or attachment has become current; False when its version is unknown.
    outdated: bool = False
    # Whether its page ("page", also for an attachment of a deleted page) or its attachment ("attachment") is a
    # deleted page or no longer exists; None while it is there. A restored page is no longer gone.
    gone: Literal["page", "attachment"] | None = None


class ModelLabel(Schema):
    """The model that wrote an answer and where the question went, as when it was written (FR-19).

    `provider` and `name` are the answering model's, None for a "not found" sentence no model was asked for. `location`
    is "cloud" when the question was sent to a cloud provider, the hub's embedding model's that searched for it or the
    answering model's, and "on_premises" when both ran on the organisation's own servers.
    """

    provider: str | None = None
    name: str | None = None
    location: Location


class VerifiedPart(Schema):
    """One part of an answer built from quotes (docs/adr/0023): a verified sentence, its quote numbers, and those of its
    quotes the answer had not shown before it. A quote is a source whose `content` is the quote's verbatim text and
    whose `number` is its quote number."""

    kind: Literal["verified"]
    text: str
    quote_numbers: list[int]
    quotes: list[ServedSource]


class RemovedPart(Schema):
    """The place of a removed sentence in an answer built from quotes: only its quotes the answer had not shown before
    it, standing alone. Its text never reaches the asker (GLOSSARY "Removed sentence")."""

    kind: Literal["removed"]
    quotes: list[ServedSource]


class UncheckedPart(Schema):
    """The place of a sentence the checking model could not check, being unreachable: only its quotes the answer had
    not shown before it, standing alone, as a removed sentence's. Its text never reaches the asker (docs/adr/0023)."""

    kind: Literal["unchecked"]
    quotes: list[ServedSource]


AnswerPart = Annotated[VerifiedPart | RemovedPart | UncheckedPart, Field(discriminator="kind")]


class ChatMessagePublic(Schema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    role: str
    content: str
    sources: list[ServedSource] | None = None
    # An answer built from quotes; None for a question, the sentence of "not found" and an answer stored before.
    parts: list[AnswerPart] | None = None
    grounded: bool | None = None
    # None for a question and an answer stored before labels.
    model: ModelLabel | None = None
    created_at: datetime
    updated_at: datetime


class ChatSessionDetailPublic(ChatSessionPublic):
    messages: list[ChatMessagePublic] = Field(default_factory=list)


class ChatStreamEvent(Schema):
    # "sentence": a verified sentence, its quote numbers and its quotes not shown before; "removed": a removed
    # sentence's quotes not shown before, without its text or why; "unchecked": the same of a sentence the checking
    # model could not check; "not_found": the sentence of "not found"; "done":
    # the answer is whole; "error".
    type: str
    content: str | None = None
    message_id: UUID | None = None
    quote_numbers: list[int] | None = None
    quotes: list[ServedSource] | None = None
    grounded: bool | None = None
    # The `done` event's: the answer's model label, None where it has none.
    model: ModelLabel | None = None
    # The `done` event's: whether the answer was cut at the most tokens its model is asked for, its last sentence
    # shown only if finished.
    cut: bool | None = None


class ReindexResponse(Schema):
    # How many current versions rebuild work was written for.
    versions: int


class IndexingDelayReason(Schema):
    # Why the last attempt did not succeed.
    reason: str
    # How many delayed versions it holds back.
    versions: int


class IndexingRebuildProgress(Schema):
    # Current versions whose rebuild is done, or that no rebuild waits for.
    done: int
    # Current versions a rebuild still waits for.
    left: int


class IndexingOverviewHub(Schema):
    """A hub as the indexing overview shows it: numbers and causes, nothing of its content (ADR 0008)."""

    id: UUID
    name: str
    # Versions whose indexing waits for a worker or is in one's hands, the delayed ones included.
    waiting: int
    # Of those, the ones after an attempt that did not succeed.
    delayed: int
    delay_reasons: list[IndexingDelayReason]
    # When the oldest delayed version was saved; null while none is delayed.
    oldest_delayed_saved_at: datetime | None
    # How far a rebuild of the hub's current versions has come; null while none is in progress.
    rebuild: IndexingRebuildProgress | None
    # Whether the hub is without its embedding model: its new versions wait for it.
    without_embedding_model: bool


class IndexingOverview(Schema):
    hubs: list[IndexingOverviewHub]
    # Whether a version has been delayed for longer than `delay_notice_minutes` since it was saved.
    delayed_too_long: bool
    delay_notice_minutes: int


class HurryResponse(Schema):
    # How many delayed rows of indexing work were made due now.
    hurried: int


# Resolve forward references (PagePublic references AttachmentPublic above).
PagePublic.model_rebuild()


class AiNoticePublic(Schema):
    """The AI notice as the caller is shown it: its version, the period of question records it names, its text, and
    whether the caller has acknowledged it."""

    version: int
    kept_days: int
    title: str
    points: list[str]
    acknowledged: bool


class AiNoticeAcknowledgmentCreate(Schema):
    """The notice the caller was shown when they pressed "I understand": its version and the period it named."""

    version: int
    kept_days: int


class AiNoticeAcknowledgmentPublic(Schema):
    """An acknowledgment of the AI notice as its user is given it back."""

    model_config = ConfigDict(from_attributes=True)

    acknowledged_at: datetime
    version: int
    kept_days: int


class SecurityEventActor(Schema):
    """Who acted, as the security events name them: their name, their email address when they have no name."""

    id: UUID
    name: str
    email: str


class SecurityEventHub(Schema):
    id: UUID
    name: str


class SecurityEventPublic(Schema):
    """A security event as system administrators read it."""

    occurred_at: datetime
    type: SecurityEventType
    actor: SecurityEventActor | None
    # The email address as given, for an event of someone without an account.
    actor_email: str | None
    # The operator of the installation acted, on the server: then neither of the two above is given.
    by_operator: bool
    object_type: SecurityEventObject | None
    object_id: str | None
    hub: SecurityEventHub | None
    outcome: SecurityEventOutcome
    source_address: str | None
    # Short values of the event's type, never text a user wrote; a time or an id as text. None only as the old or new
    # value of a setting: not set, or switched off.
    details: dict[str, str | int | float | bool | None]


class SecurityEventsPage(Schema):
    """A page of the security events, newest first; `pages` is 0 when there are none."""

    events: list[SecurityEventPublic]
    page: int
    pages: int
    total: int


class HubUsage(Schema):
    """A hub's usage over a period: its questions and the tokens in and out, a missing count as 0."""

    hub_id: UUID
    name: str
    questions: int
    tokens_in: int
    tokens_out: int


class PersonUsage(Schema):
    """A person's usage over a period, across hubs and within each hub they asked in."""

    user_id: UUID
    name: str
    email: str
    questions: int
    tokens_in: int
    tokens_out: int
    per_hub: list[HubUsage] = []


class TokensToday(Schema):
    """The tokens, in and out, a hub or a person used today (UTC), to set against its daily limit."""

    id: UUID
    name: str
    email: str | None = None
    tokens: int


class UsageToday(Schema):
    """Today's use (UTC) against each person's daily quota and each hub's daily budget (SR-12): every hub, and every
    person who asked today; both open again at `resets_at`, the next UTC midnight."""

    user_daily_tokens: int
    hub_daily_tokens: int
    resets_at: datetime
    hubs: list[TokensToday]
    people: list[TokensToday]


class Usage(Schema):
    """Usage for system administrators: numbers and names only, no text taken from a record (FR-21)."""

    hubs: list[HubUsage]
    people: list[PersonUsage]
    today: UsageToday


class LockoutPublic(Schema):
    """The lockout as system administrators read and set it: 3 to 20 failed sign-ins in a row inside a window of 1 to
    1440 minutes close sign-in for 1 to 1440 minutes, and one lockout allows 1 to 10 unlock links."""

    failed_sign_ins: whole_number(
        lockouts.FAILED_SIGN_INS_AT_LEAST, lockouts.FAILED_SIGN_INS_AT_MOST, "The failed sign-ins for a lockout"
    )
    window_minutes: whole_number(
        lockouts.MINUTES_AT_LEAST, lockouts.MINUTES_AT_MOST, "The minutes failed sign-ins are counted in"
    )
    lockout_minutes: whole_number(lockouts.MINUTES_AT_LEAST, lockouts.MINUTES_AT_MOST, "The minutes a lockout lasts")
    unlock_links_per_lockout: whole_number(
        lockouts.UNLOCK_LINKS_AT_LEAST, lockouts.UNLOCK_LINKS_AT_MOST, "The unlock links per lockout"
    )


class PasswordRulePublic(Schema):
    """The password lengths as system administrators read and set them: the shortest 8 to 64 characters, the longest
    64 to 1024."""

    shortest: whole_number(
        password_rule.SHORTEST_AT_LEAST, password_rule.SHORTEST_AT_MOST, "The shortest password"
    )
    longest: whole_number(password_rule.LONGEST_AT_LEAST, password_rule.LONGEST_AT_MOST, "The longest password")


class RequestLimitPublic(Schema):
    """The requests one network address may send a minute, as system administrators read and set it: 10 to 10000."""

    per_minute: whole_number(
        rate_limit.REQUESTS_PER_MINUTE_AT_LEAST,
        rate_limit.REQUESTS_PER_MINUTE_AT_MOST,
        "The requests per minute from one address",
    )


class LinkIntervalPublic(Schema):
    """The shortest time between two emailed links of a kind to one user, as system administrators read and set it:
    1 to 60 whole minutes."""

    minutes: whole_number(
        email_links.LINK_INTERVAL_MINUTES_AT_LEAST,
        email_links.LINK_INTERVAL_MINUTES_AT_MOST,
        "The minutes between two emailed links",
    )
