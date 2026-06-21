from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from course_work.models import HubRole


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)


class UserAdminCreate(UserCreate):
    is_superuser: bool = False
    is_active: bool = True


class UserAdminUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    is_superuser: bool | None = None


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None
    is_active: bool
    is_superuser: bool
    created_at: datetime


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None


class HubCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class HubPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class HubMembershipAssign(BaseModel):
    user_id: UUID
    role: HubRole


class HubMembershipPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    user_id: UUID
    role: HubRole
    created_at: datetime
    updated_at: datetime


class PageCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = ""
    parent_id: UUID | None = None


class PageUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = None
    parent_id: UUID | None = None


class PagePublic(BaseModel):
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
    latest_version_number: int | None = None


class PageVersionPublic(BaseModel):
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


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None


class GroupPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class GroupMemberAdd(BaseModel):
    user_id: UUID


class GroupMemberPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    group_id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime


class HubGroupPermissionAssign(BaseModel):
    group_id: UUID
    role: HubRole


class HubGroupPermissionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    group_id: UUID
    role: HubRole
    created_at: datetime
    updated_at: datetime


class AttachmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    filename: str
    content_type: str
    file_size: int
    storage_path: str
    created_by_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[misc]
    @property
    def is_image(self) -> bool:
        return self.content_type.lower().startswith("image/")


class SignedUrlResponse(BaseModel):
    url: str
    expires_in: int


class MyHubRoleResponse(BaseModel):
    role: HubRole | None
    is_superuser: bool


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    parent_comment_id: UUID | None = None


class CommentUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class CommentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    parent_comment_id: UUID | None
    body: str
    created_by_id: UUID | None
    created_by: UserBrief | None = None
    created_at: datetime
    updated_at: datetime


class ProviderModelInfo(BaseModel):
    name: str
    dim: int | None = None


class ProviderPublic(BaseModel):
    id: str
    label: str
    requires_key: bool
    supports_base_url: bool
    key_env_hint: str
    default_base_url: str | None = None
    default_temperature: float | None = None
    llm_models: list[str]
    embedding_models: list[ProviderModelInfo]
    has_llm: bool
    has_embedding: bool


class UserAISettingsUpdate(BaseModel):
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None


class UserAISettingsPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    llm_provider: str | None = None
    llm_model: str | None = None
    has_llm_api_key: bool


class SystemAISettingsUpdate(BaseModel):
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_api_key: str | None = None


class SystemAISettingsPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    embedding_provider: str | None = None
    embedding_model: str | None = None
    has_embedding_api_key: bool


class AISettingsResponse(BaseModel):
    providers: list[ProviderPublic]
    settings: UserAISettingsPublic
    is_superuser: bool


class AdminAISettingsResponse(BaseModel):
    providers: list[ProviderPublic]
    settings: SystemAISettingsPublic


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    hub_id: UUID | None = None


class ChatSessionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    hub_id: UUID | None = None
    title: str | None
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=50000)


class ChatSource(BaseModel):
    chunk_id: UUID
    page_id: UUID
    hub_id: UUID
    chunk_index: int
    source_type: str
    attachment_id: UUID | None = None
    content: str = Field(max_length=2000)
    title: str = "Unknown"


class ChatMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    role: str
    content: str
    sources: list[ChatSource] | None = None
    created_at: datetime
    updated_at: datetime


class ChatSessionDetailPublic(ChatSessionPublic):
    messages: list[ChatMessagePublic] = Field(default_factory=list)


class ChatStreamEvent(BaseModel):
    type: str  # "token", "sources", "done", "error"
    content: str | None = None
    message_id: UUID | None = None
    sources: list[ChatSource] | None = None


class ReindexResult(BaseModel):
    page_id: UUID
    status: str  # "ok" | "error"
    chunks: int | None = None
    error: str | None = None


class ReindexResponse(BaseModel):
    total_pages: int
    reindexed: int
    failed: int
    results: list[ReindexResult]


# Resolve forward references (PagePublic references AttachmentPublic above).
PagePublic.model_rebuild()
