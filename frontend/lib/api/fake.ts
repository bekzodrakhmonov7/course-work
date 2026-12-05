import { pagesUnder, RESTORABLE_DAYS, restorableUntil } from "../deleted-pages";
import { displayName } from "../utils";
import { ApiError, CODE_NEEDED } from "./errors";
import type { ApiClient } from "./client";
import type {
  AiNotice,
  AttachmentPublic,
  AttachmentVersionPublic,
  AuthenticatorSetUp,
  ChatMessagePublic,
  ChatSessionPublic,
  ChatSource,
  ChatStreamEvent,
  Quote,
  DeletedPageInTree,
  DeletedPagePublic,
  DeletedPageRead,
  Gap,
  QuestionRecordPublic,
  HubDirectoryEntry,
  HubMemberPublic,
  HubMembershipPublic,
  HubModels,
  HubPublic,
  HubRead,
  HubRole,
  IndexingOverviewHub,
  IndexStatusPublic,
  InvitationListed,
  LinkLifetimes,
  Me,
  ModelChoice,
  ModelLabel,
  NeedsAttentionEntry,
  RegisteredModel,
  UserBrief,
  PagePublic,
  PageVersionPublic,
  ProviderPublic,
  SecurityEventPublic,
  Usage,
  UserPublic,
} from "./types";

/**
 * In-memory adapter for the ApiClient seam, for tests (docs/adr/0024). It keeps and returns what a test seeds or a call
 * stores, and applies no rule of the server: no access check, no limit, no validity of a link, no derived field. A test
 * that needs a refusal names it with `refuse`; one that needs a derived field (an index status, a current version,
 * usage, what needs attention) seeds it.
 */

/** One act of deleting a page, as the fake keeps it. The pages it took out of view are in `deletedPages`. */
export interface FakeDeletion {
  id: string;
  hub_id: string;
  deleted_by: UserBrief | null;
  deleted_at: string;
  restorable_until: string;
}

/** An invitation as the fake keeps it: as the list serves it, with whether it is expired and its sender. */
export type FakeInvitation = InvitationListed;

/** A hub as the fake keeps it: with the fields a member and the hub directory are served, seeded, not derived. */
export type FakeHub = HubPublic &
  Partial<Pick<HubRead, "without_embedding_model">> &
  Partial<Pick<HubDirectoryEntry, "has_active_hub_administrator" | "archived_by_name">>;

export interface FakeApiState {
  currentUser: UserPublic | null;
  users: UserPublic[];
  invitations: FakeInvitation[];
  /** The token each invitation link carries, to the id of its invitation. Seed it: the API never shows a token. */
  invitationTokens: Record<string, string>;
  /** Every address a reset link was asked for. */
  passwordResetRequests: string[];
  /** Every address an unlock link was asked for, as it was typed. */
  unlockLinkRequests: string[];
  hubs: FakeHub[];
  /** Every page, deleted or not. A page is deleted while `deletedPages` names its deletion. */
  pages: PagePublic[];
  deletions: FakeDeletion[];
  /** The id of the deletion each deleted page belongs to, by the page's id. */
  deletedPages: Record<string, string>;
  versions: PageVersionPublic[];
  members: HubMembershipPublic[];
  attachments: AttachmentPublic[];
  /**
   * The versions of each attachment, newest first, by the attachment's id. An attachment seeded without
   * any has one: version 1, current, as large as the attachment.
   */
  attachmentVersions: Record<string, AttachmentVersionPublic[]>;
  /**
   * The bytes of each uploaded attachment version, by `attachmentBytesKey`. A version seeded without
   * any downloads as the attachment's name.
   */
  attachmentBytes: Record<string, Blob>;
  sessions: ChatSessionPublic[];
  messages: ChatMessagePublic[];
  /** Events the assistant streams back for every sent message. */
  chatReplies: ChatStreamEvent[];
  /** The longest question, in characters, as the installation sets it. */
  questionMaxChars: number;
  /** The one password every user signs in with; a change of password replaces it. */
  signInPassword: string;
  /** The secret every set-up answers with. */
  authenticatorSecret: string;
  /** The recovery codes each user has left, by the user's id. A sign-in with one of them uses it up. */
  recoveryCodes: Record<string, string[]>;
  /** The tokens of each user's remembered browsers, by the user's id: a sign-in with one is not asked for a code. */
  rememberedBrowsers: Record<string, string[]>;
  /** For how many days a browser is remembered; null while remembering is switched off. */
  rememberedBrowserDays: number | null;
  /** The two-step sign-in requirement. */
  requirement: "required" | "optional";
  /** The period of restoring: for how many days a page deleted now can be restored. */
  restorableDays: number;
  /** For how many days a question record is kept. */
  questionRecordsKeptDays: number;
  /** How long an invitation link and a reset link work. */
  linkLifetimes: LinkLifetimes;
  /** The ids of the users who have not acknowledged the AI notice as it is now; acknowledging takes a user off. */
  aiNoticeNotAcknowledgedBy: string[];
  /** What the indexing overview says of each hub, by the hub's id; what an entry leaves out is nothing. */
  indexing: Record<string, Partial<Omit<IndexingOverviewHub, "id" | "name">>>;
  /** Whether the indexing overview says the notice of a long delay is due. */
  delayedTooLong: boolean;
  /** How many times delayed work was hurried. */
  hurried: number;
  /** The gap report of each hub, by the hub's id, as the server serves it. */
  gapReports: Record<string, Gap[]>;
  /** The question records of each hub, by the hub's id, newest first as the server serves them. */
  questionRecords: Record<string, QuestionRecordPublic[]>;
  /** The "needs attention" list of each hub, by the hub's id; taking off, approving or rejecting takes an entry off. */
  needsAttention: Record<string, NeedsAttentionEntry[]>;
  /** The registered providers, in the configuration's order, with the hubs using each. */
  providers: ProviderPublic[];
  /** The security events, oldest first; served newest first, 50 a page. */
  securityEvents: SecurityEventPublic[];
  /** The usage served, whatever the period. */
  usage: Usage;
  /** Whether the session of `currentUser` is a set-up session: good for setting up an authenticator and nothing else. */
  setUpSession: boolean;
  /** The registered models, in the order of the configuration; the first on-premises one of each purpose is the default. */
  registeredModels: RegisteredModel[];
  /** Each hub's model settings, by the hub's id; a hub not named here has `fakeHubModels()`. */
  hubModels: Record<string, FakeHubModels>;
}

/** A hub's model settings as the fake keeps them: what a hub administrator reads, but the models it may choose and the
 * default's name, its answering model being "installation_default" while it follows the default. */
export type FakeHubModels = Omit<HubModels, "models" | "answering_model" | "default_answering_model"> & {
  answering_model: ModelChoice | "installation_default";
};

/** A method of the API, as `"namespace.method"`, e.g. `"auth.signIn"`. */
export type ApiMethod = {
  [N in keyof ApiClient]: `${N}.${Extract<keyof ApiClient[N], string>}`;
}[keyof ApiClient];

export interface FakeApi extends ApiClient {
  state: FakeApiState;
  /** Every later call of `method` rejects with `error` until `allow(method)`. */
  refuse: (method: ApiMethod, error: ApiError) => void;
  /** Ends a refusal `refuse` named. */
  allow: (method: ApiMethod) => void;
}

/** Where `FakeApiState.attachmentBytes` keeps the bytes of one attachment version. */
export const attachmentBytesKey = (attachmentId: string, versionNumber: number) => `${attachmentId}/${versionNumber}`;

const now = () => new Date().toISOString();
/** The server's refusal of a question, and the note an answer stops with, in a hub without its embedding model. */
export const HUB_WITHOUT_EMBEDDING_MODEL = "The hub's search is unavailable: a system administrator can restore it";
/** The indexing overview's entry of a hub with nothing waiting. */
const NOTHING_WAITING: Omit<IndexingOverviewHub, "id" | "name"> = {
  waiting: 0,
  delayed: 0,
  delay_reasons: [],
  oldest_delayed_saved_at: null,
  rebuild: null,
  without_embedding_model: false,
};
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
    has_authenticator: false,
    ...overrides,
  };
}

const HOUR_MS = 60 * 60 * 1000;
const briefOf = (user: UserPublic): UserBrief => ({ id: user.id, email: user.email, full_name: user.full_name });

export function fakeInvitation(overrides: Partial<FakeInvitation> = {}): FakeInvitation {
  return {
    id: nextId("invitation"),
    email: "invited@example.com",
    role: "user",
    status: "pending",
    expires_at: new Date(Date.now() + 72 * HOUR_MS).toISOString(),
    created_at: now(),
    expired: false,
    invited_by: null,
    ...overrides,
  };
}

export function fakeHub(overrides: Partial<FakeHub> = {}): FakeHub {
  return {
    id: nextId("hub"),
    name: "Hub",
    description: null,
    archived_at: null,
    created_at: now(),
    updated_at: now(),
    ...overrides,
  };
}

/** A question record as the server serves it to a hub administrator: an answered question, unless overridden. */
export function fakeQuestionRecord(overrides: Partial<QuestionRecordPublic> = {}): QuestionRecordPublic {
  return {
    id: nextId("record"),
    asked_on: "2026-11-17",
    question: "What is the handbook?",
    answer: "The handbook [1].",
    end: "answered",
    reason: null,
    prompt_version: 1,
    provider: "local",
    location: "on_premises",
    model: "local-answering",
    search_ms: 12,
    first_words_ms: 340,
    total_ms: 1200,
    tokens_in: null,
    tokens_out: null,
    found: [],
    named: [],
    invented: [],
    quotes: [],
    removed: [],
    reranking_scores: [],
    reranking_model: "local-reranking",
    checking_model: "local-checking",
    from_memory: false,
    ...overrides,
  };
}

/**
 * The answer to a question that ends "not found" with no model asked, as the server streams it: the sentence alone, with
 * no sources, labelled with where the question went, the on-premises default embedding model's.
 */
export function notFoundAnswer(hubName: string): ChatStreamEvent[] {
  return [
    { type: "not_found", content: `I couldn't find an answer to this in the "${hubName}" hub.` },
    { type: "done", model: { provider: null, name: null, location: "on_premises" } },
  ];
}

/** A passage as a source under an answer. */
export function fakeChatSource(overrides: Partial<ChatSource> = {}): ChatSource {
  return {
    chunk_id: "chunk-1",
    page_id: "page-1",
    hub_id: "hub-1",
    chunk_index: 0,
    source_type: "page",
    attachment_id: null,
    content: "",
    title: "Page",
    number: 1,
    version_id: null,
    version: null,
    outdated: false,
    gone: null,
    ...overrides,
  };
}

/** The model label of the answers the fake streams: the installation's default answering model, on-premises. */
const ANSWERED_BY: ModelLabel = { provider: "local", name: "local-answering", location: "on_premises" };

/** A quote: a sentence of a page word for word, with its quote number. */
export function fakeQuote(number: number, content: string, overrides: Partial<Quote> = {}): Quote {
  return { ...fakeChatSource({ chunk_id: `chunk-${number}`, content, version: 1 }), number, ...overrides };
}

/**
 * An answer built from quotes, as the server streams it: each sentence with its quote numbers and those of its quotes
 * not shown before (`sentences`: text, quote numbers, quotes), or a removed sentence with only those quotes
 * (`{ removed: quotes }`), then `done`.
 */
export function quotedAnswer(
  sentences: ([string, number[], Quote[]] | { removed: Quote[] } | { unchecked: Quote[] })[],
): ChatStreamEvent[] {
  return [
    ...sentences.map((s): ChatStreamEvent => {
      if ("removed" in s) return { type: "removed", quotes: s.removed };
      if ("unchecked" in s) return { type: "unchecked", quotes: s.unchecked };
      const [content, quote_numbers, quotes] = s;
      return { type: "sentence", content, quote_numbers, quotes };
    }),
    { type: "done", grounded: true, model: ANSWERED_BY },
  ];
}

/** The version of the AI notice, as the server has it now. */
const AI_NOTICE_VERSION = 3;

/** The AI notice as the server words it, with the period `keptDays`. */
function aiNotice(keptDays: number, acknowledged: boolean): AiNotice {
  return {
    version: AI_NOTICE_VERSION,
    kept_days: keptDays,
    title: "Before you ask",
    points: [
      "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on " +
        "anything important, open the source under the answer or ask a person.",
      `Every question and its answer are kept as a record for ${keptDays} days, even if you delete the chat.`,
      "The hub's administrators may read questions and answers to improve the documentation, and its editors the " +
        "questions that went unanswered; your name is never shown beside a question. System administrators see only " +
        "how many questions you asked and how many tokens their answers used.",
      "Records are used to improve the documentation and the assistant, never to judge you.",
      "Do not put anything personal in a question.",
    ],
    acknowledged,
  };
}

/** A membership to seed `state.members` with: the user has this hub role in the hub. */
export function fakeMembership(hubId: string, userId: string, role: HubRole = "viewer"): HubMembershipPublic {
  return { hub_id: hubId, user_id: userId, role, granted_by: null, created_at: now(), updated_at: now() };
}

export function fakePage(overrides: Partial<PagePublic> = {}): PagePublic {
  // Seeded current at its newest version unless told otherwise.
  const latest = overrides.latest_version_number ?? 1;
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
    latest_version_number: latest,
    current_version_number: latest,
    index_status: null,
    rejection: null,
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
    index_status: null,
    ...overrides,
  };
}

/** The models the fake registers: an on-premises provider "local" and a cloud provider "cloud". */
const FAKE_REGISTERED_MODELS: RegisteredModel[] = [
  { provider: "local", name: "local-answering", purpose: "answering", location: "on_premises" },
  { provider: "local", name: "bge-m3", purpose: "embedding", location: "on_premises" },
  { provider: "cloud", name: "cloud-answering", purpose: "answering", location: "cloud" },
  { provider: "cloud", name: "cloud-embedding", purpose: "embedding", location: "cloud" },
];

/** A hub's model settings to seed `state.hubModels` with: those of a new hub, "local only" with the on-premises defaults. */
export function fakeHubModels(overrides: Partial<FakeHubModels> = {}): FakeHubModels {
  return {
    policy: "local_only",
    answering_model: "installation_default",
    embedding_model: { provider: "local", name: "bge-m3" },
    ...overrides,
  };
}

export function createFakeApi(seed: Partial<FakeApiState> = {}): FakeApi {
  const state: FakeApiState = {
    currentUser: null,
    users: [],
    invitations: [],
    invitationTokens: {},
    passwordResetRequests: [],
    unlockLinkRequests: [],
    hubs: [],
    pages: [],
    deletions: [],
    deletedPages: {},
    versions: [],
    members: [],
    attachments: [],
    attachmentVersions: {},
    attachmentBytes: {},
    sessions: [],
    messages: [],
    chatReplies: quotedAnswer([["Hello.", [1], [fakeQuote(1, "Hello, newcomer.")]]]),
    questionMaxChars: 2000,
    signInPassword: "password",
    authenticatorSecret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
    recoveryCodes: {},
    rememberedBrowsers: {},
    rememberedBrowserDays: 7,
    requirement: "optional",
    restorableDays: RESTORABLE_DAYS,
    questionRecordsKeptDays: 365,
    linkLifetimes: { invitation_hours: 72, reset_link_hours: 1 },
    aiNoticeNotAcknowledgedBy: [],
    indexing: {},
    delayedTooLong: false,
    hurried: 0,
    gapReports: {},
    questionRecords: {},
    needsAttention: {},
    providers: [],
    securityEvents: [],
    usage: {
      hubs: [],
      people: [],
      today: { user_daily_tokens: 200000, hub_daily_tokens: 2000000, resets_at: "2026-11-23T00:00:00Z", hubs: [], people: [] },
    },
    setUpSession: false,
    registeredModels: FAKE_REGISTERED_MODELS,
    hubModels: {},
    ...seed,
  };

  const notFound = (what: string) => new ApiError(`${what} not found`, 404);
  /** The signed-in user: the browser's session. */
  const signedIn = (): UserPublic => state.currentUser ?? raise(new ApiError("Authentication required", 401));
  /** Opens the user's session, a set-up session while two-step sign-in is required and they have no authenticator. */
  const sessionOf = (user: UserPublic) => {
    state.currentUser = user;
    state.setUpSession = state.requirement === "required" && !user.has_authenticator;
    return { user: whoAmI(user) };
  };
  const whoAmI = (user: UserPublic): Me => ({
    ...user,
    set_up_due: state.setUpSession,
    two_step_sign_in_required: state.requirement === "required",
    restorable_days: state.restorableDays,
  });
  const hub = (id: string) => state.hubs.find((h) => h.id === id) ?? raise(notFound("Hub"));
  const providerNamed = (name: string) => state.providers.find((p) => p.name === name) ?? raise(notFound("Provider"));
  const invitation = (id: string) => state.invitations.find((i) => i.id === id) ?? raise(notFound("Invitation"));
  const modelsOf = (hubId: string): FakeHubModels => (state.hubModels[hubId] ??= fakeHubModels());
  const isDeleted = (p: PagePublic): boolean => p.id in state.deletedPages;
  const page = (hubId: string, id: string) =>
    state.pages.find((p) => p.hub_id === hubId && p.id === id && !isDeleted(p)) ?? raise(notFound("Page"));
  const attachmentOf = (pageId: string, attachmentId: string): AttachmentPublic =>
    state.attachments.find((a) => a.id === attachmentId && a.page_id === pageId) ?? raise(notFound("Attachment"));
  // An attachment seeded without versions is given its one version, with an id of its own, when first read.
  const versionsOf = (attachment: AttachmentPublic): AttachmentVersionPublic[] =>
    (state.attachmentVersions[attachment.id] ??= [
      {
        id: nextId("attachment-version"),
        version_number: 1,
        file_size: attachment.file_size,
        uploaded_by_name: null,
        created_at: attachment.created_at,
        is_current: true,
        index_status: null,
      },
    ]);
  const bytesOf = (attachment: AttachmentPublic, versionNumber: number): Blob =>
    state.attachmentBytes[attachmentBytesKey(attachment.id, versionNumber)] ??
    new Blob([attachment.filename], { type: attachment.content_type });
  /** A version tried again waits for the worker: its index status, queued. */
  const queued = (version: { id: string; created_at: string; index_status?: IndexStatusPublic | null }) =>
    (version.index_status = {
      reason: null,
      delayed: false,
      next_attempt_at: null,
      fragments: [],
      note: null,
      version_id: version.id,
      saved_at: version.created_at,
      ...version.index_status,
      state: "queued",
    });
  /** Make `content` the page's text, as a new version with the next number. */
  const appendVersion = (p: PagePublic, content: string): void => {
    const author = state.currentUser;
    Object.assign(p, {
      content,
      updated_at: now(),
      updated_by_id: author?.id ?? null,
      updated_by: author ? briefOf(author) : null,
    });
    const pageVersions = state.versions.filter((v) => v.page_id === p.id);
    const number = Math.max(p.latest_version_number ?? 0, ...pageVersions.map((v) => v.version_number)) + 1;
    pageVersions.forEach((v) => (v.is_latest = false));
    state.versions.push(
      fakeVersion({
        page_id: p.id,
        version_number: number,
        title: p.title,
        content,
        created_by_id: author?.id ?? null,
        created_by: author ? briefOf(author) : null,
        is_latest: true,
      })
    );
    p.latest_version_number = number;
  };
  /** The page and the pages under it that went with it in its deletion. */
  const comesBackWith = (pageId: string): string[] => [
    pageId,
    ...pagesUnder(state.pages, pageId, (p) => state.deletedPages[p.id] === state.deletedPages[pageId]),
  ];
  const deletionOf = (p: PagePublic): FakeDeletion => state.deletions.find((d) => d.id === state.deletedPages[p.id])!;
  /** The page above the deleted page that was deleted, with it, or null for the page that was deleted. */
  const deletedWith = (p: PagePublic): PagePublic | null => {
    let top: PagePublic | null = null;
    for (let parent = state.pages.find((q) => q.id === p.parent_id); parent; ) {
      if (state.deletedPages[parent.id] !== state.deletedPages[p.id] || parent === top) break;
      top = parent;
      const grandparentId = parent.parent_id;
      parent = state.pages.find((q) => q.id === grandparentId);
    }
    return top;
  };
  const entryOf = (p: PagePublic): DeletedPagePublic => {
    const deletion = deletionOf(p);
    return {
      id: p.id,
      title: p.title,
      pages_under: comesBackWith(p.id).length - 1,
      deleted_by: deletion.deleted_by,
      deleted_at: deletion.deleted_at,
      restorable_until: deletion.restorable_until,
      parent_is_deleted: p.parent_id !== null && p.parent_id in state.deletedPages,
      deleted_with: deletedWith(p)?.title ?? null,
    };
  };
  const readOf = (p: PagePublic): DeletedPageRead => {
    const childPagesOf = (above: PagePublic): DeletedPageInTree[] =>
      state.pages
        .filter((c) => c.parent_id === above.id && state.deletedPages[c.id] === state.deletedPages[above.id])
        .map((c) => ({ id: c.id, title: c.title, may_restore: true, child_pages: childPagesOf(c) }));
    return { ...entryOf(p), content: p.content, attachments: [...p.attachments], child_pages: childPagesOf(p) };
  };
  const member = (membership: HubMembershipPublic): HubMemberPublic => {
    const user = state.users.find((u) => u.id === membership.user_id) ?? raise(notFound("User"));
    return { ...membership, email: user.email, full_name: user.full_name };
  };
  /** Make the user a member with this hub role, or change the hub role they have. */
  const setHubRole = (hubId: string, userId: string, role: HubRole): HubMembershipPublic => {
    const existing = state.members.find((m) => m.hub_id === hubId && m.user_id === userId);
    if (existing) return Object.assign(existing, { role, granted_by: state.currentUser?.id ?? null, updated_at: now() });
    const created = { ...fakeMembership(hubId, userId, role), granted_by: state.currentUser?.id ?? null };
    state.members.push(created);
    return created;
  };
  const directoryEntry = (h: FakeHub): HubDirectoryEntry => ({
    id: h.id,
    name: h.name,
    description: h.description,
    has_active_hub_administrator: h.has_active_hub_administrator ?? true,
    archived_at: h.archived_at,
    archived_by_name: h.archived_by_name ?? null,
    policy: modelsOf(h.id).policy,
    embedding_model: { ...modelsOf(h.id).embedding_model },
  });
  const authenticatorSetUpOf = (user: UserPublic): AuthenticatorSetUp => {
    const secret = state.authenticatorSecret;
    const account = encodeURIComponent(`Wiki:${user.email}`);
    return { secret, otpauth_uri: `otpauth://totp/${account}?secret=${secret}&issuer=Course%20Work%20Wiki` };
  };
  let recoveryCodeSets = 0;
  /** Gives the user a new set of ten recovery codes in place of the set they had. */
  const issueRecoveryCodes = (user: UserPublic): string[] => {
    const set = String(++recoveryCodeSets).padStart(4, "0");
    const codes = Array.from({ length: 10 }, (_, i) => `FAKE-${set}-CODE-${String(i).padStart(4, "0")}`);
    state.recoveryCodes[user.id] = [...codes];
    return codes;
  };
  const removeAuthenticatorOf = (user: UserPublic): void => {
    user.has_authenticator = false;
    delete state.recoveryCodes[user.id];
    delete state.rememberedBrowsers[user.id];
  };
  /** The installation's default of the purpose: its first on-premises model. */
  const defaultOf = (purpose: RegisteredModel["purpose"]): ModelChoice => {
    const { provider, name } = state.registeredModels.find((m) => m.purpose === purpose && m.location === "on_premises")!;
    return { provider, name };
  };
  const hubModelsOf = (hubId: string): HubModels => {
    const models = modelsOf(hubId);
    const following = models.answering_model === "installation_default";
    return {
      ...structuredClone(models),
      answering_model: {
        ...(models.answering_model === "installation_default" ? defaultOf("answering") : models.answering_model),
        installation_default: following,
      },
      default_answering_model: defaultOf("answering"),
      models: state.registeredModels.filter((m) => m.purpose === "answering"),
    };
  };
  /** The entry of the hub's "needs attention" list naming the version, taken off the list. */
  const takeOffTheList = (hubId: string, versionId: string): void => {
    state.needsAttention[hubId] = (state.needsAttention[hubId] ?? []).filter((e) => e.version_id !== versionId);
  };
  let browsersRemembered = 0;
  const settings = () => ({ requirement: state.requirement, remembered_browser_days: state.rememberedBrowserDays });

  const client: ApiClient = {
    auth: {
      signIn: async ({ email, password, code, remember_browser, remembered_browser_token }) => {
        const user = state.users.find((u) => u.email.toLowerCase() === email.toLowerCase());
        if (!user || password !== state.signInPassword) throw new ApiError("Incorrect email or password", 401);
        let recoveryCodesLeft: number | undefined;
        let rememberedBrowserToken: string | undefined;
        const remembered = (state.rememberedBrowsers[user.id] ?? []).includes(remembered_browser_token ?? "");
        // A user with an authenticator is asked for a code, unless the browser was remembered for them.
        if (user.has_authenticator && !remembered) {
          if (!code) {
            throw new ApiError("Enter the code from your authenticator.", 401, undefined, {
              code: CODE_NEEDED,
              rememberedBrowserDays: state.rememberedBrowserDays,
            });
          }
          const codes = state.recoveryCodes[user.id] ?? [];
          if (codes.includes(code)) {
            state.recoveryCodes[user.id] = codes.filter((c) => c !== code);
            recoveryCodesLeft = codes.length - 1;
          } else if (remember_browser) {
            rememberedBrowserToken = `fake-browser-token-${++browsersRemembered}`;
            (state.rememberedBrowsers[user.id] ??= []).push(rememberedBrowserToken);
          }
        }
        return { ...sessionOf(user), recoveryCodesLeft, rememberedBrowserToken };
      },
      me: async () => whoAmI(signedIn()),
      signOut: async () => {
        state.currentUser = null;
        state.setUpSession = false;
      },
      changePassword: async ({ new_password }) => {
        state.signInPassword = new_password;
      },
      beginAuthenticatorSetUp: async () => authenticatorSetUpOf(signedIn()),
      completeAuthenticatorSetUp: async () => {
        const user = signedIn();
        user.has_authenticator = true;
        const recoveryCodes = issueRecoveryCodes(user);
        // A set-up session is replaced by the ordinary session.
        if (state.setUpSession) sessionOf(user);
        return { recoveryCodes };
      },
      newRecoveryCodes: async () => issueRecoveryCodes(signedIn()),
      beginAuthenticatorMove: async () => authenticatorSetUpOf(signedIn()),
      turnOffAuthenticator: async () => removeAuthenticatorOf(signedIn()),
      forgetRememberedBrowsers: async () => {
        delete state.rememberedBrowsers[signedIn().id];
      },
      requestPasswordReset: async (email) => {
        state.passwordResetRequests.push(email);
      },
      requestUnlockLink: async (email) => {
        state.unlockLinkRequests.push(email);
      },
      unlock: async () => {},
      resetPassword: async ({ password }) => {
        state.signInPassword = password;
      },
    },
    hubs: {
      list: async () => [...state.hubs],
      get: async (hubId): Promise<HubRead> => ({
        without_embedding_model: false,
        ...hub(hubId),
        policy: modelsOf(hubId).policy,
      }),
      create: async (payload) => {
        const created = fakeHub({ name: payload.name, description: payload.description ?? null });
        state.hubs.push(created);
        state.hubModels[created.id] = fakeHubModels({
          policy: payload.policy ?? "local_only",
          embedding_model: payload.embedding_model ?? defaultOf("embedding"),
        });
        setHubRole(created.id, payload.hub_administrator_id, "admin");
        return created;
      },
      myRole: async (hubId) => {
        const user = signedIn();
        const membership =
          state.members.find((m) => m.hub_id === hubId && m.user_id === user.id) ??
          raise(new ApiError("Hub access required", 403));
        return { role: membership.role };
      },
      listMembers: async (hubId) => state.members.filter((m) => m.hub_id === hubId).map(member),
      assignMember: async (hubId, payload) => {
        const user =
          payload.email !== undefined
            ? (state.users.find((u) => u.email === payload.email.toLowerCase()) ??
              raise(new ApiError("No user has this email address.", 404)))
            : (state.users.find((u) => u.id === payload.user_id) ?? raise(notFound("User")));
        return member(setHubRole(hubId, user.id, payload.role));
      },
      removeMember: async (hubId, userId) => {
        state.members = state.members.filter((m) => !(m.hub_id === hubId && m.user_id === userId));
      },
      models: async (hubId) => hubModelsOf(hubId),
      changeModels: async (hubId, change) => {
        if (change.answering_model) modelsOf(hubId).answering_model = change.answering_model;
        return hubModelsOf(hubId);
      },
      directory: async () =>
        [...state.hubs].sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id)).map(directoryEntry),
      nameHubAdministrator: async (hubId, userId) => {
        hub(hubId).has_active_hub_administrator = true;
        return setHubRole(hubId, userId, "admin");
      },
      archive: async (hubId) => {
        const archived = hub(hubId);
        archived.archived_at = now();
        archived.archived_by_name = state.currentUser ? displayName(state.currentUser) : null;
        return directoryEntry(archived);
      },
      bringBack: async (hubId) => {
        const broughtBack = hub(hubId);
        broughtBack.archived_at = null;
        broughtBack.archived_by_name = null;
        return directoryEntry(broughtBack);
      },
    },
    pages: {
      list: async (hubId) => state.pages.filter((p) => p.hub_id === hubId && !isDeleted(p)),
      get: async (hubId, pageId) => page(hubId, pageId),
      create: async (hubId, payload) => {
        const author = state.currentUser;
        const created = fakePage({
          hub_id: hubId,
          title: payload.title,
          content: payload.content ?? "",
          parent_id: payload.parent_id ?? null,
          created_by_id: author?.id ?? null,
          latest_version_number: 0,
          current_version_number: null,
        });
        appendVersion(created, created.content);
        state.pages.push(created);
        return created;
      },
      update: async (hubId, pageId, payload) => {
        const target = page(hubId, pageId);
        const { content, ...rest } = payload;
        Object.assign(target, rest);
        // Only a change of the text writes a version; a rename or a move does not.
        if (content != null && content !== target.content) appendVersion(target, content);
        else target.updated_at = now();
        return target;
      },
      remove: async (hubId, pageId) => {
        const target = page(hubId, pageId);
        const deletedAt = new Date();
        const deletion: FakeDeletion = {
          id: nextId("deletion"),
          hub_id: hubId,
          deleted_by: state.currentUser ? briefOf(state.currentUser) : null,
          deleted_at: deletedAt.toISOString(),
          restorable_until: restorableUntil(state.restorableDays, deletedAt),
        };
        state.deletions.push(deletion);
        // A page under it deleted earlier keeps its own deletion.
        for (const id of [target.id, ...pagesUnder(state.pages, target.id)]) state.deletedPages[id] ??= deletion.id;
      },
      versions: async (hubId, pageId) => (page(hubId, pageId), state.versions.filter((v) => v.page_id === pageId)),
      restoreVersion: async (hubId, pageId, versionId) => {
        const target = page(hubId, pageId);
        const version = state.versions.find((v) => v.id === versionId) ?? raise(notFound("Version"));
        // Restoring creates a new version rather than rewriting history.
        target.title = version.title;
        appendVersion(target, version.content);
        return target;
      },
      tryAgain: async (_hubId, pageId, versionId) =>
        queued(state.versions.find((v) => v.id === versionId && v.page_id === pageId) ?? raise(notFound("Version"))),
    },
    deletedPages: {
      list: async (hubId) =>
        state.pages
          .filter((p) => p.hub_id === hubId && isDeleted(p) && deletedWith(p) === null)
          .map(entryOf)
          .sort((a, b) => Date.parse(b.deleted_at) - Date.parse(a.deleted_at)),
      get: async (hubId, pageId) =>
        readOf(state.pages.find((p) => p.hub_id === hubId && p.id === pageId && isDeleted(p)) ?? raise(notFound("Page"))),
      restore: async (hubId, pageId) => {
        const target =
          state.pages.find((p) => p.hub_id === hubId && p.id === pageId && isDeleted(p)) ?? raise(notFound("Page"));
        const parentIsDeleted = entryOf(target).parent_is_deleted;
        const deletionId = state.deletedPages[pageId];
        for (const id of comesBackWith(pageId)) delete state.deletedPages[id];
        if (parentIsDeleted) target.parent_id = null;
        if (!Object.values(state.deletedPages).includes(deletionId)) {
          state.deletions = state.deletions.filter((d) => d.id !== deletionId);
        }
        return target;
      },
    },
    gapReport: {
      read: async (hubId) => [...(state.gapReports[hubId] ?? [])],
    },
    questionRecords: {
      list: async (hubId, filters = {}) => {
        const page = filters.page ?? 1;
        const matching = (state.questionRecords[hubId] ?? []).filter(
          (r) =>
            (!filters.end || r.end === filters.end) &&
            (!filters.from || r.asked_on >= filters.from) &&
            (!filters.to || r.asked_on <= filters.to)
        );
        return {
          records: structuredClone(matching.slice((page - 1) * 50, page * 50)),
          page,
          pages: Math.ceil(matching.length / 50),
          total: matching.length,
        };
      },
      export: async (hubId, format) => {
        const records = state.questionRecords[hubId] ?? [];
        const type = format === "json" ? "application/json" : "text/csv; charset=utf-8";
        return { blob: new Blob([JSON.stringify(records)], { type }), filename: `question-records-${hubId}.${format}` };
      },
    },
    needsAttention: {
      list: async (hubId) => [...(state.needsAttention[hubId] ?? [])],
      takeOff: async (hubId, versionId) => takeOffTheList(hubId, versionId),
      approve: async (hubId, versionId) => takeOffTheList(hubId, versionId),
      reject: async (hubId, versionId) => takeOffTheList(hubId, versionId),
    },
    attachments: {
      upload: async (hubId, pageId, file) => {
        const target = page(hubId, pageId);
        const at = now();
        const contentType = file.type || "application/octet-stream";
        const bytes = new Blob([file], { type: contentType });
        const version = (number: number): AttachmentVersionPublic => ({
          id: nextId("attachment-version"),
          version_number: number,
          file_size: file.size,
          uploaded_by_name: state.currentUser ? displayName(state.currentUser) : null,
          created_at: at,
          is_current: true,
          index_status: null,
        });
        // A name the page has takes a new version.
        const named = state.attachments.find((a) => a.page_id === target.id && a.filename === file.name);
        if (named) {
          const earlier = versionsOf(named).map((v) => ({ ...v, is_current: false }));
          const added = version(earlier.length + 1);
          state.attachmentVersions[named.id] = [added, ...earlier];
          state.attachmentBytes[attachmentBytesKey(named.id, added.version_number)] = bytes;
          const changed: Partial<AttachmentPublic> = {
            updated_at: at,
            version_count: added.version_number,
            file_size: file.size,
            current_version_number: added.version_number,
          };
          for (const entry of [named, ...target.attachments.filter((a) => a.id === named.id)]) {
            Object.assign(entry, changed);
          }
          return named;
        }
        const created: AttachmentPublic = {
          id: nextId("att"),
          page_id: target.id,
          filename: file.name,
          content_type: contentType,
          file_size: file.size,
          created_by_id: state.currentUser?.id ?? null,
          created_at: at,
          updated_at: at,
          is_image: contentType.startsWith("image/"),
          is_searchable: !contentType.startsWith("image/"),
          version_count: 1,
          current_version_number: 1,
          index_status: null,
        };
        state.attachments.push(created);
        target.attachments.push(created);
        state.attachmentVersions[created.id] = [version(1)];
        state.attachmentBytes[attachmentBytesKey(created.id, 1)] = bytes;
        return created;
      },
      list: async (_hubId, pageId) =>
        state.attachments
          .filter((a) => a.page_id === pageId)
          .sort((a, b) => b.created_at.localeCompare(a.created_at)),
      download: async (_hubId, pageId, attachmentId) => {
        const att = attachmentOf(pageId, attachmentId);
        return bytesOf(att, att.current_version_number ?? att.version_count);
      },
      versions: async (_hubId, pageId, attachmentId) => [...versionsOf(attachmentOf(pageId, attachmentId))],
      tryAgain: async (_hubId, pageId, attachmentId, versionId) =>
        queued(
          versionsOf(attachmentOf(pageId, attachmentId)).find((v) => v.id === versionId) ??
            raise(notFound("Attachment version"))
        ),
      downloadVersion: async (_hubId, pageId, attachmentId, versionNumber) =>
        bytesOf(attachmentOf(pageId, attachmentId), versionNumber),
      remove: async (_hubId, pageId, attachmentId) => {
        const doomed = attachmentOf(pageId, attachmentId);
        state.attachments = state.attachments.filter((a) => a !== doomed);
        for (const p of state.pages) p.attachments = p.attachments.filter((a) => a.id !== doomed.id);
        for (const { version_number } of versionsOf(doomed)) {
          delete state.attachmentBytes[attachmentBytesKey(doomed.id, version_number)];
        }
        delete state.attachmentVersions[doomed.id];
      },
    },
    users: {
      list: async () => [...state.users],
      update: async (userId, payload) =>
        Object.assign(state.users.find((u) => u.id === userId) ?? raise(notFound("User")), payload),
      resetAuthenticator: async (userId) =>
        removeAuthenticatorOf(state.users.find((u) => u.id === userId) ?? raise(notFound("User"))),
    },
    twoStepSignIn: {
      settings: async () => settings(),
      changeSettings: async ({ requirement, remembered_browser_days: days }) => {
        if (requirement !== undefined) state.requirement = requirement;
        if (days !== undefined) state.rememberedBrowserDays = days;
        return settings();
      },
    },
    indexing: {
      overview: async () => ({
        hubs: [...state.hubs]
          .sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id))
          .map((h) => ({ id: h.id, name: h.name, ...NOTHING_WAITING, ...state.indexing[h.id] })),
        delayed_too_long: state.delayedTooLong,
        delay_notice_minutes: 15,
      }),
      hurry: async () => {
        state.hurried += 1;
        return { hurried: Object.values(state.indexing).reduce((sum, h) => sum + (h.delayed ?? 0), 0) };
      },
    },
    providers: {
      list: async () => structuredClone(state.providers),
      switchingOff: async (name) => ({ ...providerNamed(name).hubs }),
      switchOff: async (name) => {
        const provider = providerNamed(name);
        provider.switched_on = false;
        return structuredClone(provider);
      },
      switchOn: async (name) => {
        const provider = providerNamed(name);
        provider.switched_on = true;
        return structuredClone(provider);
      },
    },
    periodOfRestoring: {
      get: async () => ({ restorable_days: state.restorableDays }),
      set: async (days) => {
        state.restorableDays = days;
        return { restorable_days: days };
      },
    },
    questionRecordsPeriod: {
      get: async () => ({ kept_days: state.questionRecordsKeptDays }),
      set: async (days) => {
        state.questionRecordsKeptDays = days;
        return { kept_days: days };
      },
    },
    linkLifetimes: {
      get: async () => ({ ...state.linkLifetimes }),
      set: async (lifetimes) => {
        state.linkLifetimes = { ...lifetimes };
        return { ...state.linkLifetimes };
      },
    },
    securityEvents: {
      list: async (filters = {}) => {
        const page = filters.page ?? 1;
        const at = (iso: string) => Date.parse(iso);
        const matching = state.securityEvents
          .filter(
            (e) =>
              (!filters.type || e.type === filters.type) &&
              (!filters.hub_id || e.hub?.id === filters.hub_id) &&
              (!filters.actor_id || e.actor?.id === filters.actor_id) &&
              (!filters.outcome || e.outcome === filters.outcome) &&
              (!filters.from || at(e.occurred_at) >= at(filters.from)) &&
              (!filters.to || at(e.occurred_at) < at(filters.to))
          )
          .reverse();
        return {
          events: structuredClone(matching.slice((page - 1) * 50, page * 50)),
          page,
          pages: Math.ceil(matching.length / 50),
          total: matching.length,
        };
      },
    },
    usage: {
      read: async () => structuredClone(state.usage),
    },
    invitations: {
      create: async (payload) => {
        const created = fakeInvitation({
          email: payload.email,
          role: payload.role ?? "user",
          invited_by: state.currentUser ? briefOf(state.currentUser) : null,
          expires_at: new Date(Date.now() + state.linkLifetimes.invitation_hours * HOUR_MS).toISOString(),
        });
        state.invitations.push(created);
        return created;
      },
      list: async () => state.invitations.filter((i) => i.status === "pending").reverse(),
      resend: async (invitationId) =>
        Object.assign(invitation(invitationId), {
          expires_at: new Date(Date.now() + state.linkLifetimes.invitation_hours * HOUR_MS).toISOString(),
          expired: false,
          invited_by: state.currentUser ? briefOf(state.currentUser) : null,
        }),
      revoke: async (invitationId) => {
        invitation(invitationId).status = "revoked";
      },
      accept: async (payload) => {
        const accepted = invitation(state.invitationTokens[payload.token]);
        const user = fakeUser({ email: accepted.email, full_name: payload.full_name, role: accepted.role });
        state.users.push(user);
        accepted.status = "accepted";
        return sessionOf(user);
      },
    },
    aiNotice: {
      read: async () =>
        aiNotice(state.questionRecordsKeptDays, !state.aiNoticeNotAcknowledgedBy.includes(signedIn().id)),
      acknowledge: async () => {
        const user = signedIn();
        state.aiNoticeNotAcknowledgedBy = state.aiNoticeNotAcknowledgedBy.filter((id) => id !== user.id);
        return { acknowledged_at: now(), version: AI_NOTICE_VERSION, kept_days: state.questionRecordsKeptDays };
      },
    },
    chat: {
      limits: async () => ({ question_max_chars: state.questionMaxChars }),
      listSessions: async (hubId) => state.sessions.filter((s) => s.hub_id === hubId),
      createSession: async (payload) => {
        const session: ChatSessionPublic = {
          id: nextId("session"),
          user_id: signedIn().id,
          hub_id: payload.hub_id,
          title: payload.title ?? null,
          created_at: now(),
          updated_at: now(),
        };
        state.sessions.push(session);
        return session;
      },
      getSession: async (sessionId) => {
        const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
        return { ...session, messages: state.messages.filter((m) => m.session_id === sessionId) };
      },
      renameSession: async (sessionId, title) => {
        const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
        session.title = title;
        return { ...session };
      },
      deleteSession: async (sessionId) => {
        state.sessions = state.sessions.filter((s) => s.id !== sessionId);
      },
      sendMessage: (sessionId, payload) => ({
        async *[Symbol.asyncIterator]() {
          state.messages.push({
            id: nextId("msg"),
            session_id: sessionId,
            role: "user",
            content: payload.content,
            sources: null,
            parts: null,
            grounded: null,
            model: null,
            created_at: now(),
            updated_at: now(),
          });
          yield* state.chatReplies;
        },
      }),
    },
  };

  // Every method rejects with the error a test named until it is allowed again (`refuse`, `allow`).
  const refusals = new Map<string, ApiError>();
  const namespaces = client as unknown as Record<string, Record<string, (...args: unknown[]) => unknown>>;
  for (const [namespace, methods] of Object.entries(namespaces)) {
    for (const [name, method] of Object.entries(methods)) {
      const key = `${namespace}.${name}`;
      methods[name] = (...args: unknown[]) => {
        const refusal = refusals.get(key);
        if (!refusal) return method(...args);
        // A streamed answer is refused as the client refuses it: when it is read.
        if (key === "chat.sendMessage") {
          return {
            async *[Symbol.asyncIterator]() {
              throw refusal;
            },
          };
        }
        return Promise.reject(refusal);
      };
    }
  }
  return Object.assign(client, {
    state,
    refuse: (method: ApiMethod, error: ApiError) => void refusals.set(method, error),
    allow: (method: ApiMethod) => void refusals.delete(method),
  });
}

function raise(err: Error): never {
  throw err;
}
