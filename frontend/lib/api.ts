const API_BASE = "/api";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name?: string | null;
}

export interface ApiErrorBody {
  detail: string;
}

export class ApiRequestError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message: string;
    try {
      const body = await res.json();
      message = (body as ApiErrorBody).detail || `HTTP ${res.status}`;
    } catch {
      // Non-JSON error response (proxy HTML, server down, etc.)
      if (res.status === 401) message = "Authentication required";
      else if (res.status === 403) message = "Permission denied";
      else if (res.status === 404) message = "Not found";
      else if (res.status === 409) message = "Conflict — already exists";
      else if (res.status === 422) message = "Invalid request data";
      else if (res.status >= 500) message = "Server error";
      else message = `Request failed (HTTP ${res.status})`;
    }
    throw new ApiRequestError(message, res.status);
  }
  // 204 No Content (and any empty body) has nothing to parse as JSON.
  if (res.status === 204 || res.headers.get("content-length") === "0") {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export async function register(
  payload: RegisterPayload
): Promise<UserPublic> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    console.error("Network error:", err);
    throw new Error("Unable to connect to server. Is the backend running?");
  }
  return handleResponse<UserPublic>(res);
}

export async function login(
  email: string,
  password: string
): Promise<TokenResponse> {
  const formData = new URLSearchParams();
  formData.append("username", email);
  formData.append("password", password);

  let res: Response;
  try {
    res = await fetch(`${API_BASE}/auth/token`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: formData.toString(),
    });
  } catch (err) {
    console.error("Network error:", err);
    throw new Error("Unable to connect to server. Is the backend running?");
  }
  return handleResponse<TokenResponse>(res);
}

export async function getMe(token: string): Promise<UserPublic> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/auth/me`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
  } catch (err) {
    console.error("Network error:", err);
    throw new Error("Unable to connect to server. Is the backend running?");
  }
  return handleResponse<UserPublic>(res);
}

export async function fetchWithAuth<T>(
  url: string,
  token: string,
  options?: RequestInit
): Promise<T> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  if (options?.body && typeof options.body === "string") {
    headers["Content-Type"] = "application/json";
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${url}`, {
      ...options,
      headers: { ...options?.headers, ...headers },
    });
  } catch (err) {
    // fetch() throws TypeError on network failures (server down, CORS, DNS, etc.)
    console.error("Network error:", err);
    throw new Error("Unable to connect to server. Is the backend running?");
  }
  return handleResponse<T>(res);
}

export interface HubPublic {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface UserBrief {
  id: string;
  email: string;
  full_name: string | null;
}

export interface PagePublic {
  id: string;
  hub_id: string;
  parent_id: string | null;
  title: string;
  content: string;
  created_by_id: string | null;
  updated_by_id: string | null;
  created_by: UserBrief | null;
  updated_by: UserBrief | null;
  created_at: string;
  updated_at: string;
  attachments: AttachmentPublic[];
  latest_version_number?: number | null;
}

export interface AttachmentPublic {
  id: string;
  page_id: string;
  filename: string;
  content_type: string;
  file_size: number;
  storage_path: string;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  is_image: boolean;
}

export interface SignedUrlResponse {
  url: string;
  expires_in: number;
}

export interface PageCreatePayload {
  title: string;
  content?: string;
  parent_id?: string | null;
}

export interface PageUpdatePayload {
  title?: string;
  content?: string;
  parent_id?: string | null;
}

export interface PageVersionPublic {
  id: string;
  page_id: string;
  version_number: number;
  title: string;
  content: string;
  created_by_id: string | null;
  created_by: UserBrief | null;
  is_latest: boolean;
  created_at: string;
}

export interface MyHubRole {
  role: "viewer" | "editor" | "admin" | null;
  is_superuser: boolean;
}

export interface ProviderModelInfo {
  name: string;
  dim?: number | null;
}

export interface ProviderPublic {
  id: string;
  label: string;
  requires_key: boolean;
  supports_base_url: boolean;
  key_env_hint: string;
  default_base_url: string | null;
  default_temperature: number | null;
  llm_models: string[];
  embedding_models: ProviderModelInfo[];
  has_llm: boolean;
  has_embedding: boolean;
}

export interface UserAISettingsPublic {
  llm_provider: string | null;
  llm_model: string | null;
  has_llm_api_key: boolean;
}

export interface SystemAISettingsPublic {
  embedding_provider: string | null;
  embedding_model: string | null;
  has_embedding_api_key: boolean;
}

export interface AISettingsResponse {
  providers: ProviderPublic[];
  settings: UserAISettingsPublic;
  is_superuser: boolean;
}

export interface AdminAISettingsResponse {
  providers: ProviderPublic[];
  settings: SystemAISettingsPublic;
}

export interface UserAISettingsUpdatePayload {
  llm_provider?: string | null;
  llm_model?: string | null;
  llm_api_key?: string | null;
}

export interface SystemAISettingsUpdatePayload {
  embedding_provider?: string | null;
  embedding_model?: string | null;
  embedding_api_key?: string | null;
}

export interface HubMembershipPublic {
  hub_id: string;
  user_id: string;
  role: "viewer" | "editor" | "admin";
  created_at: string;
  updated_at: string;
}

export interface HubCreatePayload {
  name: string;
  description?: string | null;
}

export async function createHub(
  payload: HubCreatePayload,
  token: string
): Promise<HubPublic> {
  return fetchWithAuth<HubPublic>("/hubs", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchHubs(token: string): Promise<HubPublic[]> {
  return fetchWithAuth<HubPublic[]>("/hubs", token);
}

export async function fetchHub(
  hubId: string,
  token: string
): Promise<HubPublic> {
  return fetchWithAuth<HubPublic>(`/hubs/${hubId}`, token);
}

export async function fetchMyHubRole(
  hubId: string,
  token: string
): Promise<MyHubRole> {
  return fetchWithAuth<MyHubRole>(`/hubs/${hubId}/my-role`, token);
}

export async function fetchHubPages(
  hubId: string,
  token: string
): Promise<PagePublic[]> {
  return fetchWithAuth<PagePublic[]>(`/hubs/${hubId}/pages`, token);
}

export async function fetchPage(
  hubId: string,
  pageId: string,
  token: string
): Promise<PagePublic> {
  return fetchWithAuth<PagePublic>(
    `/hubs/${hubId}/pages/${pageId}`,
    token
  );
}

export async function createPage(
  hubId: string,
  payload: PageCreatePayload,
  token: string
): Promise<PagePublic> {
  return fetchWithAuth<PagePublic>(`/hubs/${hubId}/pages`, token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updatePage(
  hubId: string,
  pageId: string,
  payload: PageUpdatePayload,
  token: string
): Promise<PagePublic> {
  return fetchWithAuth<PagePublic>(
    `/hubs/${hubId}/pages/${pageId}`,
    token,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export async function fetchPageVersions(
  hubId: string,
  pageId: string,
  token: string
): Promise<PageVersionPublic[]> {
  return fetchWithAuth<PageVersionPublic[]>(
    `/hubs/${hubId}/pages/${pageId}/versions`,
    token
  );
}

export async function restorePageVersion(
  hubId: string,
  pageId: string,
  versionId: string,
  token: string
): Promise<PagePublic> {
  return fetchWithAuth<PagePublic>(
    `/hubs/${hubId}/pages/${pageId}/versions/${versionId}/restore`,
    token,
    { method: "POST" }
  );
}

export async function uploadAttachment(
  hubId: string,
  pageId: string,
  file: File,
  token: string
): Promise<AttachmentPublic> {
  const formData = new FormData();
  formData.append("file", file);
  return fetchWithAuth<AttachmentPublic>(
    `/hubs/${hubId}/pages/${pageId}/attachments`,
    token,
    {
      method: "POST",
      body: formData,
    }
  );
}

export async function getAttachmentSignedUrl(
  hubId: string,
  pageId: string,
  attachmentId: string,
  token: string,
  expiresIn: number = 900
): Promise<SignedUrlResponse> {
  return fetchWithAuth<SignedUrlResponse>(
    `/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/signed-url?expires_in=${expiresIn}`,
    token
  );
}

export async function downloadAttachment(
  hubId: string,
  pageId: string,
  attachmentId: string,
  token: string
): Promise<Blob> {
  const res = await fetch(
    `${API_BASE}/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/download`,
    {
      headers: { Authorization: `Bearer ${token}` },
    }
  );
  if (!res.ok) {
    let message: string;
    try {
      const body = await res.json();
      message = (body as ApiErrorBody).detail || `HTTP ${res.status}`;
    } catch {
      message = `Download failed (HTTP ${res.status})`;
    }
    throw new ApiRequestError(message, res.status);
  }
  return res.blob();
}

export interface CommentPublic {
  id: string;
  page_id: string;
  parent_comment_id: string | null;
  body: string;
  created_by_id: string | null;
  created_by: UserBrief | null;
  created_at: string;
  updated_at: string;
}

export interface CommentCreatePayload {
  body: string;
  parent_comment_id?: string | null;
}

export interface CommentUpdatePayload {
  body: string;
}

export async function listComments(
  hubId: string,
  pageId: string,
  token: string
): Promise<CommentPublic[]> {
  return fetchWithAuth<CommentPublic[]>(
    `/hubs/${hubId}/pages/${pageId}/comments`,
    token
  );
}

export async function createComment(
  hubId: string,
  pageId: string,
  payload: CommentCreatePayload,
  token: string
): Promise<CommentPublic> {
  return fetchWithAuth<CommentPublic>(
    `/hubs/${hubId}/pages/${pageId}/comments`,
    token,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function updateComment(
  hubId: string,
  pageId: string,
  commentId: string,
  payload: CommentUpdatePayload,
  token: string
): Promise<CommentPublic> {
  return fetchWithAuth<CommentPublic>(
    `/hubs/${hubId}/pages/${pageId}/comments/${commentId}`,
    token,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export async function deleteComment(
  hubId: string,
  pageId: string,
  commentId: string,
  token: string
): Promise<void> {
  await fetchWithAuth<void>(
    `/hubs/${hubId}/pages/${pageId}/comments/${commentId}`,
    token,
    { method: "DELETE" }
  );
}

// --- Admin: Users ---

export interface UserAdminCreatePayload {
  email: string;
  password: string;
  full_name?: string | null;
  is_superuser?: boolean;
  is_active?: boolean;
}

export interface UserAdminUpdatePayload {
  full_name?: string | null;
  is_active?: boolean;
  is_superuser?: boolean;
}

export async function listUsers(token: string): Promise<UserPublic[]> {
  return fetchWithAuth<UserPublic[]>("/users", token);
}

export async function createUser(
  payload: UserAdminCreatePayload,
  token: string
): Promise<UserPublic> {
  return fetchWithAuth<UserPublic>("/users", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateUser(
  userId: string,
  payload: UserAdminUpdatePayload,
  token: string
): Promise<UserPublic> {
  return fetchWithAuth<UserPublic>(`/users/${userId}`, token, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

// --- Admin: Groups ---

export interface GroupPublic {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface GroupCreatePayload {
  name: string;
  description?: string | null;
}

export interface GroupUpdatePayload {
  name?: string;
  description?: string | null;
}

export interface GroupMemberPublic {
  group_id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
}

export interface GroupMemberAddPayload {
  user_id: string;
}

export async function listGroups(token: string): Promise<GroupPublic[]> {
  return fetchWithAuth<GroupPublic[]>("/groups", token);
}

export async function fetchGroup(
  groupId: string,
  token: string
): Promise<GroupPublic> {
  return fetchWithAuth<GroupPublic>(`/groups/${groupId}`, token);
}

export async function createGroup(
  payload: GroupCreatePayload,
  token: string
): Promise<GroupPublic> {
  return fetchWithAuth<GroupPublic>("/groups", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateGroup(
  groupId: string,
  payload: GroupUpdatePayload,
  token: string
): Promise<GroupPublic> {
  return fetchWithAuth<GroupPublic>(`/groups/${groupId}`, token, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteGroup(
  groupId: string,
  token: string
): Promise<void> {
  await fetchWithAuth<void>(`/groups/${groupId}`, token, {
    method: "DELETE",
  });
}

export async function listGroupMembers(
  groupId: string,
  token: string
): Promise<GroupMemberPublic[]> {
  return fetchWithAuth<GroupMemberPublic[]>(`/groups/${groupId}/members`, token);
}

export async function addGroupMember(
  groupId: string,
  payload: GroupMemberAddPayload,
  token: string
): Promise<GroupMemberPublic> {
  return fetchWithAuth<GroupMemberPublic>(`/groups/${groupId}/members`, token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function removeGroupMember(
  groupId: string,
  userId: string,
  token: string
): Promise<void> {
  await fetchWithAuth<void>(`/groups/${groupId}/members/${userId}`, token, {
    method: "DELETE",
  });
}

// --- Hub Administration ---

export interface HubMembershipAssignPayload {
  user_id: string;
  role: "viewer" | "editor" | "admin";
}

export interface HubGroupPermissionPublic {
  hub_id: string;
  group_id: string;
  role: "viewer" | "editor" | "admin";
  created_at: string;
  updated_at: string;
}

export interface HubGroupPermissionAssignPayload {
  group_id: string;
  role: "viewer" | "editor" | "admin";
}

export async function listHubMembers(
  hubId: string,
  token: string
): Promise<HubMembershipPublic[]> {
  return fetchWithAuth<HubMembershipPublic[]>(`/hubs/${hubId}/members`, token);
}

export async function assignHubMember(
  hubId: string,
  payload: HubMembershipAssignPayload,
  token: string
): Promise<HubMembershipPublic> {
  return fetchWithAuth<HubMembershipPublic>(`/hubs/${hubId}/members`, token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listHubGroupPermissions(
  hubId: string,
  token: string
): Promise<HubGroupPermissionPublic[]> {
  return fetchWithAuth<HubGroupPermissionPublic[]>(
    `/hubs/${hubId}/group-permissions`,
    token
  );
}

export async function assignHubGroupPermission(
  hubId: string,
  payload: HubGroupPermissionAssignPayload,
  token: string
): Promise<HubGroupPermissionPublic> {
  return fetchWithAuth<HubGroupPermissionPublic>(
    `/hubs/${hubId}/group-permissions`,
    token,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function revokeHubGroupPermission(
  hubId: string,
  groupId: string,
  token: string
): Promise<void> {
  await fetchWithAuth<void>(
    `/hubs/${hubId}/group-permissions/${groupId}`,
    token,
    { method: "DELETE" }
  );
}

// --- Chat ---

export interface ChatSessionPublic {
  id: string;
  user_id: string;
  hub_id: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessagePublic {
  id: string;
  session_id: string;
  role: string;
  content: string;
  sources: ChatSource[] | null;
  created_at: string;
  updated_at: string;
}

export interface ChatSource {
  chunk_id: string;
  page_id: string;
  hub_id: string;
  chunk_index: number;
  source_type: string;
  attachment_id: string | null;
  content: string;
  title: string;
}

export interface ChatSessionDetailPublic extends ChatSessionPublic {
  messages: ChatMessagePublic[];
}

export interface ChatSessionCreatePayload {
  title?: string | null;
  hub_id?: string | null;
}

export interface ChatMessageCreatePayload {
  content: string;
}

export interface ChatStreamEvent {
  type: string;
  content?: string | null;
  message_id?: string | null;
  sources?: ChatSource[] | null;
}

export async function listChatSessions(
  token: string,
  hubId?: string | null
): Promise<ChatSessionPublic[]> {
  const query = hubId ? `?hub_id=${encodeURIComponent(hubId)}` : "";
  return fetchWithAuth<ChatSessionPublic[]>(`/chat/sessions${query}`, token);
}

export async function createChatSession(
  payload: ChatSessionCreatePayload,
  token: string
): Promise<ChatSessionPublic> {
  return fetchWithAuth<ChatSessionPublic>("/chat/sessions", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getChatSession(
  sessionId: string,
  token: string
): Promise<ChatSessionDetailPublic> {
  return fetchWithAuth<ChatSessionDetailPublic>(`/chat/sessions/${sessionId}`, token);
}

export async function deleteChatSession(
  sessionId: string,
  token: string
): Promise<void> {
  await fetchWithAuth<void>(`/chat/sessions/${sessionId}`, token, {
    method: "DELETE",
  });
}

export async function sendChatMessage(
  sessionId: string,
  payload: ChatMessageCreatePayload,
  token: string,
  onEvent: (event: ChatStreamEvent) => void
): Promise<void> {
  // Bypass the Next.js dev proxy for SSE streaming — the proxy buffers
  // the entire response, which defeats token-by-token streaming.
  const baseUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
  const res = await fetch(`${baseUrl}/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    let message: string;
    try {
      const body = await res.json();
      message = (body as { detail?: string }).detail || `HTTP ${res.status}`;
    } catch {
      message = `Request failed (HTTP ${res.status})`;
    }
    throw new ApiRequestError(message, res.status);
  }

  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error("No response body");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split("\n");
    buffer = lines.pop() || "";

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const jsonStr = line.slice(6);
        if (jsonStr) {
          try {
            const event = JSON.parse(jsonStr) as ChatStreamEvent;
            onEvent(event);
            if (event.type === "done" || event.type === "error") {
              return;
            }
          } catch {
            // Ignore malformed SSE lines
          }
        }
      }
    }
  }
}

// --- AI Settings ---

export async function fetchMyAISettings(token: string): Promise<AISettingsResponse> {
  return fetchWithAuth<AISettingsResponse>("/me/ai-settings", token);
}

export async function updateMyAISettings(
  payload: UserAISettingsUpdatePayload,
  token: string
): Promise<UserAISettingsPublic> {
  return fetchWithAuth<UserAISettingsPublic>("/me/ai-settings", token, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function fetchAdminAISettings(token: string): Promise<AdminAISettingsResponse> {
  return fetchWithAuth<AdminAISettingsResponse>("/admin/ai-settings", token);
}

export async function updateAdminAISettings(
  payload: SystemAISettingsUpdatePayload,
  token: string
): Promise<SystemAISettingsPublic> {
  return fetchWithAuth<SystemAISettingsPublic>("/admin/ai-settings", token, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}
