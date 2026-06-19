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

export interface ApiError {
  detail: string;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message: string;
    try {
      const body = await res.json();
      message = (body as ApiError).detail || `HTTP ${res.status}`;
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
    throw new Error(message);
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
