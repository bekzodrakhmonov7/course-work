import { ApiError } from "./errors";
import type { ApiClient } from "./client";
import type {
  AttachmentPublic,
  ChatMessagePublic,
  ChatSessionPublic,
  ChatStreamEvent,
  HubMembershipPublic,
  HubPublic,
  HubRole,
  MyHubRole,
  PagePublic,
  PageVersionPublic,
  UserPublic,
} from "./types";

/**
 * In-memory adapter for the ApiClient seam. Pages render against it in tests
 * without a backend. State is plain arrays you can seed and inspect.
 */
export interface FakeApiState {
  currentUser: UserPublic | null;
  users: UserPublic[];
  hubs: HubPublic[];
  pages: PagePublic[];
  versions: PageVersionPublic[];
  members: HubMembershipPublic[];
  attachments: AttachmentPublic[];
  sessions: ChatSessionPublic[];
  messages: ChatMessagePublic[];
  /** Events the assistant streams back for every sent message. */
  chatReplies: ChatStreamEvent[];
  signInPassword: string;
}

export interface FakeApi extends ApiClient {
  state: FakeApiState;
}

const now = () => new Date().toISOString();
let seq = 0;
const nextId = (prefix: string) => `${prefix}-${++seq}`;

export function fakeUser(overrides: Partial<UserPublic> = {}): UserPublic {
  return {
    id: nextId("user"),
    email: "someone@example.com",
    full_name: "Someone",
    is_active: true,
    role: "user",
    created_at: now(),
    ...overrides,
  };
}

export function fakeHub(overrides: Partial<HubPublic> = {}): HubPublic {
  return { id: nextId("hub"), name: "Hub", description: null, created_at: now(), updated_at: now(), ...overrides };
}

export function fakePage(overrides: Partial<PagePublic> = {}): PagePublic {
  return {
    id: nextId("page"),
    hub_id: "hub-1",
    parent_id: null,
    title: "Page",
    content: "<p></p>",
    created_by_id: null,
    updated_by_id: null,
    created_by: null,
    updated_by: null,
    created_at: now(),
    updated_at: now(),
    attachments: [],
    latest_version_number: 1,
    ...overrides,
  };
}

export function fakeVersion(overrides: Partial<PageVersionPublic> = {}): PageVersionPublic {
  return {
    id: nextId("ver"),
    page_id: "page-1",
    version_number: 1,
    title: "Page",
    content: "<p></p>",
    created_by_id: null,
    created_by: null,
    is_latest: true,
    created_at: now(),
    ...overrides,
  };
}

export function createFakeApi(seed: Partial<FakeApiState> = {}): FakeApi {
  const state: FakeApiState = {
    currentUser: null,
    users: [],
    hubs: [],
    pages: [],
    versions: [],
    members: [],
    attachments: [],
    sessions: [],
    messages: [],
    chatReplies: [{ type: "token", content: "Hello" }, { type: "done" }],
    signInPassword: "password",
    ...seed,
  };

  const notFound = (what: string) => new ApiError(`${what} not found`, 404);
  const requireUser = (): UserPublic => {
    if (!state.currentUser) throw new ApiError("Authentication required", 401);
    return state.currentUser;
  };
  const hub = (id: string) => state.hubs.find((h) => h.id === id) ?? raise(notFound("Hub"));
  const page = (hubId: string, id: string) =>
    state.pages.find((p) => p.hub_id === hubId && p.id === id) ?? raise(notFound("Page"));

  const hasActiveHubAdministrator = (hubId: string) =>
    state.members.some(
      (m) => m.hub_id === hubId && m.role === "admin" && state.users.some((u) => u.id === m.user_id && u.is_active)
    );
  /** Make the user a member with this hub role, or change the hub role they have. */
  const setHubRole = (hubId: string, userId: string, role: HubRole): HubMembershipPublic => {
    const existing = state.members.find((m) => m.hub_id === hubId && m.user_id === userId);
    if (existing) {
      existing.role = role;
      existing.updated_at = now();
      return existing;
    }
    const created: HubMembershipPublic = { hub_id: hubId, user_id: userId, role, created_at: now(), updated_at: now() };
    state.members.push(created);
    return created;
  };

  const api: FakeApi = {
    state,
    auth: {
      register: async (payload) => {
        if (state.users.some((u) => u.email === payload.email)) {
          throw new ApiError("Email already registered", 409);
        }
        const user = fakeUser({ email: payload.email, full_name: payload.full_name ?? null });
        state.users.push(user);
        return user;
      },
      signIn: async (email, password) => {
        const user = state.users.find((u) => u.email === email);
        if (!user || password !== state.signInPassword) {
          throw new ApiError("Incorrect email or password", 401);
        }
        state.currentUser = user;
        return { token: `fake-token-${user.id}`, user };
      },
      me: async (token) => {
        const user = state.users.find((u) => token === `fake-token-${u.id}`);
        if (!user) throw new ApiError("Authentication required", 401);
        state.currentUser = user;
        return user;
      },
    },
    hubs: {
      list: async () => (requireUser(), [...state.hubs]),
      get: async (hubId) => (requireUser(), hub(hubId)),
      create: async (payload) => {
        requireUser();
        if (!state.users.some((u) => u.id === payload.hub_administrator_id)) throw notFound("User");
        const created = fakeHub({ name: payload.name, description: payload.description ?? null });
        state.hubs.push(created);
        // The named user is the hub's only member; the creator is one only by naming themselves.
        state.members.push({
          hub_id: created.id,
          user_id: payload.hub_administrator_id,
          role: "admin",
          created_at: now(),
          updated_at: now(),
        });
        return created;
      },
      myRole: async (hubId): Promise<MyHubRole> => {
        const user = requireUser();
        hub(hubId);
        const membership = state.members.find((m) => m.hub_id === hubId && m.user_id === user.id);
        return { role: membership?.role ?? null, global_role: user.role };
      },
      listMembers: async (hubId) => (requireUser(), hub(hubId), state.members.filter((m) => m.hub_id === hubId)),
      assignMember: async (hubId, payload) => {
        requireUser();
        hub(hubId);
        return setHubRole(hubId, payload.user_id, payload.role);
      },
      directory: async () => {
        requireUser();
        return state.hubs.map((h) => ({
          id: h.id,
          name: h.name,
          description: h.description,
          has_active_hub_administrator: hasActiveHubAdministrator(h.id),
        }));
      },
      nameHubAdministrator: async (hubId, userId) => {
        requireUser();
        hub(hubId);
        if (hasActiveHubAdministrator(hubId)) {
          throw new ApiError(
            "This hub already has an active hub administrator. Hub roles in it are given by its hub administrators.",
            409
          );
        }
        const named = state.users.find((u) => u.id === userId) ?? raise(notFound("User"));
        if (!named.is_active) {
          throw new ApiError("This user is deactivated. Name an active user hub administrator.", 400);
        }
        return setHubRole(hubId, userId, "admin");
      },
    },
    pages: {
      list: async (hubId) => (requireUser(), hub(hubId), state.pages.filter((p) => p.hub_id === hubId)),
      get: async (hubId, pageId) => (requireUser(), page(hubId, pageId)),
      create: async (hubId, payload) => {
        const user = requireUser();
        hub(hubId);
        const created = fakePage({
          hub_id: hubId,
          title: payload.title,
          content: payload.content ?? "",
          parent_id: payload.parent_id ?? null,
          created_by_id: user.id,
        });
        state.pages.push(created);
        return created;
      },
      update: async (hubId, pageId, payload) => {
        requireUser();
        const target = page(hubId, pageId);
        Object.assign(target, payload, { updated_at: now() });
        return target;
      },
      remove: async (hubId, pageId) => {
        requireUser();
        const target = page(hubId, pageId);
        state.pages = state.pages.filter((p) => p !== target);
      },
      versions: async (hubId, pageId) => (requireUser(), page(hubId, pageId), state.versions.filter((v) => v.page_id === pageId)),
      restoreVersion: async (hubId, pageId, versionId) => {
        const user = requireUser();
        const target = page(hubId, pageId);
        const version = state.versions.find((v) => v.id === versionId) ?? raise(notFound("Version"));
        // Restoring creates a new version rather than rewriting history.
        const pageVersions = state.versions.filter((v) => v.page_id === pageId);
        const nextNumber = Math.max(0, ...pageVersions.map((v) => v.version_number)) + 1;
        pageVersions.forEach((v) => (v.is_latest = false));
        state.versions.push(
          fakeVersion({
            page_id: pageId,
            version_number: nextNumber,
            title: version.title,
            content: version.content,
            created_by_id: user.id,
            created_by: { id: user.id, email: user.email, full_name: user.full_name },
            is_latest: true,
          })
        );
        Object.assign(target, {
          title: version.title,
          content: version.content,
          latest_version_number: nextNumber,
          updated_at: now(),
        });
        return target;
      },
    },
    attachments: {
      upload: async (hubId, pageId, file) => {
        const user = requireUser();
        const target = page(hubId, pageId);
        const created: AttachmentPublic = {
          id: nextId("att"),
          page_id: target.id,
          filename: file.name,
          content_type: file.type,
          file_size: file.size,
          created_by_id: user.id,
          created_at: now(),
          updated_at: now(),
          is_image: file.type.startsWith("image/"),
        };
        state.attachments.push(created);
        target.attachments.push(created);
        return created;
      },
      signedUrl: async (hubId, pageId, attachmentId, expiresIn = 900) => {
        requireUser();
        page(hubId, pageId);
        const att = state.attachments.find((a) => a.id === attachmentId) ?? raise(notFound("Attachment"));
        // As the backend does: a signed link is made for an image and nothing else.
        if (!att.is_image) throw new ApiError("A signed link is made for images only", 400);
        return { url: `blob:fake/${attachmentId}`, expires_in: expiresIn };
      },
      download: async (hubId, pageId, attachmentId) => {
        requireUser();
        page(hubId, pageId);
        const att = state.attachments.find((a) => a.id === attachmentId) ?? raise(notFound("Attachment"));
        return new Blob([att.filename], { type: att.content_type });
      },
    },
    users: {
      list: async () => (requireUser(), [...state.users]),
      create: async (payload) => {
        requireUser();
        const user = fakeUser({
          email: payload.email,
          full_name: payload.full_name ?? null,
          role: payload.role ?? "user",
          is_active: payload.is_active ?? true,
        });
        state.users.push(user);
        return user;
      },
      update: async (userId, payload) => {
        requireUser();
        const user = state.users.find((u) => u.id === userId) ?? raise(notFound("User"));
        Object.assign(user, payload);
        return user;
      },
    },
    chat: {
      listSessions: async (hubId) => {
        requireUser();
        return state.sessions.filter((s) => s.hub_id === hubId);
      },
      createSession: async (payload) => {
        const user = requireUser();
        const session: ChatSessionPublic = {
          id: nextId("session"),
          user_id: user.id,
          hub_id: payload.hub_id,
          title: payload.title ?? null,
          created_at: now(),
          updated_at: now(),
        };
        state.sessions.push(session);
        return session;
      },
      getSession: async (sessionId) => {
        requireUser();
        const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
        return { ...session, messages: state.messages.filter((m) => m.session_id === sessionId) };
      },
      deleteSession: async (sessionId) => {
        requireUser();
        state.sessions = state.sessions.filter((s) => s.id !== sessionId);
      },
      sendMessage: (sessionId, payload) => ({
        async *[Symbol.asyncIterator]() {
          requireUser();
          if (!state.sessions.some((s) => s.id === sessionId)) throw notFound("Chat session");
          state.messages.push({
            id: nextId("msg"),
            session_id: sessionId,
            role: "user",
            content: payload.content,
            sources: null,
            created_at: now(),
            updated_at: now(),
          });
          for (const event of state.chatReplies) yield event;
        },
      }),
    },
  };
  return api;
}

function raise(err: Error): never {
  throw err;
}
