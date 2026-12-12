import { RESTORABLE_DAYS } from "../deleted-pages";
import { displayName } from "../utils";
import { ApiError } from "./errors";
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
  SessionTimes,
  AttachmentLimits,
  IndexingSettings,
  AssistantSettings,
  UsageLimits,
  Lockout,
  PasswordRule,
  RequestLimit,
  LinkInterval,
  MailSettings,
  MailTestOutcome,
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
 * stores, and applies no rule of the server: no access check, no check of a password or a code, no limit, no validity
 * of a link, no filter, order or page of a list. A test that needs a refusal names it with `refuse`; one that needs a
 * field the server derives (an index status, a current version, a new version, a set-up session, what a deleted page
 * brings back, the page of a filtered list) seeds it, or the answer itself.
 *
 * What it does beyond keeping: it makes ids, times, a secret and recovery codes up; it finds what an id names, with a
 * 404 when nothing has it; and a call stores its own effect on what it names (a page saved has the fields sent, a page
 * deleted or restored is out of view or back, an invitation revoked or an entry taken off is off its list, set-up done
 * ends a set-up session). It keeps four small derivations whose removal would have every test seed them: who-am-I
 * copies the two-step requirement and the period of restoring from the settings it keeps, a hub's models name the
 * installation's default answering model, a hub not seeded otherwise has an active hub administrator, and an upload is
 * an image, and not searchable, by its type.
 */

/** A deleted page as the fake keeps it, by the page's id: what the server says of it beside the page itself in `pages`. */
export type FakeDeletedPage = Omit<DeletedPageRead, "id" | "title" | "content" | "attachments">;

/** An invitation as the fake keeps it: as the list serves it, with whether it is expired and its sender. */
export type FakeInvitation = InvitationListed;

/** A hub as the fake keeps it: with the fields a member and the hub directory are served, seeded, not derived. */
export type FakeHub = HubPublic &
  Partial<Pick<HubRead, "without_embedding_model">> &
  Partial<Pick<HubDirectoryEntry, "has_active_hub_administrator" | "archived_by_name">>;

export interface FakeApiState {
  currentUser: UserPublic | null;
  users: UserPublic[];
  /** The invitations the list serves, in its order; revoking one takes it off. */
  invitations: FakeInvitation[];
  /** The token each invitation link carries, to the id of its invitation. Seed it: the API never shows a token. */
  invitationTokens: Record<string, string>;
  /** Every address a reset link was asked for. */
  passwordResetRequests: string[];
  /** Every address an unlock link was asked for, as it was typed. */
  unlockLinkRequests: string[];
  hubs: FakeHub[];
  /** Every page, deleted or not. A page is deleted while `deletedPages` has it. */
  pages: PagePublic[];
  /** The deleted pages, by the page's id, in the order the list of deleted pages serves them. */
  deletedPages: Record<string, FakeDeletedPage>;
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
  /** The password a change or a reset of password last sent; null until one does. */
  password: string | null;
  /** What a sign-in answers besides the session: the recovery codes left, the token of a browser remembered. */
  signInAnswer: { recoveryCodesLeft?: number; rememberedBrowserToken?: string };
  /** The secret every set-up answers with. */
  authenticatorSecret: string;
  /** The recovery codes last given to each user, by the user's id. */
  recoveryCodes: Record<string, string[]>;
  /** The tokens of each user's remembered browsers, by the user's id; forgetting them takes the user's off. */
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
  /** How long a session lasts unused and at most. */
  sessionTimes: SessionTimes;
  /** The largest attachment and the largest an Office file may unpack to. */
  attachmentLimits: AttachmentLimits;
  /** When a delay is noticed, how many versions a hub may have waiting, and the passage size and overlap. */
  indexingSettings: IndexingSettings;
  /** What the assistant is given and waits for. */
  assistant: AssistantSettings;
  /** The questions per minute and the daily token quotas. */
  usageLimits: UsageLimits;
  lockout: Lockout;
  passwordRule: PasswordRule;
  requestLimit: RequestLimit;
  linkInterval: LinkInterval;
  /** The mail server in force, and what a test mail through it comes to. */
  mailSettings: MailSettings;
  testMail: MailTestOutcome;
  /** The ids of the users who have not acknowledged the AI notice as it is now; acknowledging takes a user off. */
  aiNoticeNotAcknowledgedBy: string[];
  /** What the indexing overview says of each hub, by the hub's id; what an entry leaves out is nothing. */
  indexing: Record<string, Partial<Omit<IndexingOverviewHub, "id" | "name">>>;
  /** Whether the indexing overview says the notice of a long delay is due. */
  delayedTooLong: boolean;
  /** How many delayed versions hurrying says it tried again. */
  hurried: number;
  /** The gap report of each hub, by the hub's id, as the server serves it. */
  gapReports: Record<string, Gap[]>;
  /** The question records of each hub, by the hub's id, as the server serves them: one page, whatever the filters. */
  questionRecords: Record<string, QuestionRecordPublic[]>;
  /** The "needs attention" list of each hub, by the hub's id; taking off, approving or rejecting takes an entry off. */
  needsAttention: Record<string, NeedsAttentionEntry[]>;
  /** The registered providers, in the configuration's order, with the hubs using each. */
  providers: ProviderPublic[];
  /** The security events as the server serves them, newest first: one page, whatever the filters. */
  securityEvents: SecurityEventPublic[];
  /** The usage served, whatever the period. */
  usage: Usage;
  /**
   * Whether the session of `currentUser` is a set-up session: good for setting up an authenticator and nothing else.
   * Seed it: a sign-in or an accepted invitation leaves it as it is; set-up done and signing out end it.
   */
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

/** A registered provider as the registry lists it: on premises, switched on, no access key and no hub, unless given. */
export function fakeProvider(overrides: Partial<ProviderPublic> = {}): ProviderPublic {
  return {
    name: "provider",
    kind: "ollama",
    address: null,
    location: "on_premises",
    access_key_set: false,
    models: [],
    switched_on: true,
    hubs: { answering: 0, embedding: 0 },
    ...overrides,
  };
}

/** A model of a registered provider: no dimensions, limit or mark, unless given. */
export function fakeProviderModel(
  name: string,
  purpose: ProviderPublic["models"][number]["purpose"],
  overrides: Partial<ProviderPublic["models"][number]> = {}
): ProviderPublic["models"][number] {
  return {
    name,
    purpose,
    dimensions: null,
    default: false,
    limit: null,
    takes_no_temperature: false,
    no_thinking: false,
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

export function fakeDeletedPage(overrides: Partial<FakeDeletedPage> = {}): FakeDeletedPage {
  return {
    deleted_by: null,
    deleted_at: now(),
    restorable_until: now(),
    pages_under: 0,
    parent_is_deleted: false,
    deleted_with: null,
    child_pages: [],
    ...overrides,
  };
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
    password: null,
    signInAnswer: {},
    authenticatorSecret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
    recoveryCodes: {},
    rememberedBrowsers: {},
    rememberedBrowserDays: 7,
    requirement: "optional",
    restorableDays: RESTORABLE_DAYS,
    questionRecordsKeptDays: 365,
    linkLifetimes: { invitation_hours: 72, reset_link_hours: 1 },
    sessionTimes: { idle_minutes: 30, lifetime_hours: 12 },
    attachmentLimits: { largest_attachment_mb: 25, largest_unpacked_attachment_mb: 100 },
    indexingSettings: {
      delay_notice_minutes: 15,
      most_waiting_versions: 100,
      passage_size_tokens: 500,
      passage_overlap_tokens: 50,
    },
    assistant: {
      chat_exchanges_sent: 3,
      sentences_given: 10,
      prompt_max_tokens: 16500,
      question_max_chars: 2000,
      answer_first_token_wait_seconds: 120,
      answer_between_tokens_wait_seconds: 60,
    },
    usageLimits: { questions_per_minute: 20, user_daily_tokens: 200000, hub_daily_tokens: 2000000 },
    lockout: { failed_sign_ins: 5, window_minutes: 15, lockout_minutes: 15, unlock_links_per_lockout: 3 },
    passwordRule: { shortest: 12, longest: 128 },
    requestLimit: { per_minute: 100 },
    linkInterval: { minutes: 1 },
    mailSettings: {
      host: "127.0.0.1",
      port: 1025,
      tls: "none",
      username: null,
      password_set: false,
      timeout_seconds: 10,
      sender: "Wiki <wiki@localhost>",
    },
    testMail: { sent: true, error: null },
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
  /** Opens the user's session; whether it is a set-up session is what `setUpSession` says. */
  const sessionOf = (user: UserPublic) => {
    state.currentUser = user;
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
  /** Who changed a page last, and when: the signed-in user, now. */
  const changedNow = () => {
    const author = state.currentUser;
    return { updated_at: now(), updated_by_id: author?.id ?? null, updated_by: author ? briefOf(author) : null };
  };
  const deletedPage = (hubId: string, id: string): PagePublic =>
    state.pages.find((p) => p.hub_id === hubId && p.id === id && isDeleted(p)) ?? raise(notFound("Page"));
  const readOf = (p: PagePublic): DeletedPageRead => ({
    ...structuredClone(state.deletedPages[p.id]),
    id: p.id,
    title: p.title,
    content: p.content,
    attachments: [...p.attachments],
  });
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
  const settings = () => ({ requirement: state.requirement, remembered_browser_days: state.rememberedBrowserDays });

  const client: ApiClient = {
    auth: {
      signIn: async ({ email }) => ({
        ...sessionOf(state.users.find((u) => u.email === email) ?? raise(notFound("User"))),
        ...state.signInAnswer,
      }),
      me: async () => whoAmI(signedIn()),
      signOut: async () => {
        state.currentUser = null;
        state.setUpSession = false;
      },
      changePassword: async ({ new_password }) => {
        state.password = new_password;
      },
      beginAuthenticatorSetUp: async () => authenticatorSetUpOf(signedIn()),
      completeAuthenticatorSetUp: async () => {
        const user = signedIn();
        user.has_authenticator = true;
        const recoveryCodes = issueRecoveryCodes(user);
        // A set-up session is replaced by the ordinary session.
        state.setUpSession = false;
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
        state.password = password;
      },
      passwordRule: async () => ({ ...state.passwordRule }),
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
          state.members.find((m) => m.hub_id === hubId && m.user_id === user.id) ?? raise(notFound("Membership"));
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
        state.hubs.map(directoryEntry),
      nameHubAdministrator: async (hubId, userId) => setHubRole(hub(hubId).id, userId, "admin"),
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
        const created = fakePage({
          hub_id: hubId,
          title: payload.title,
          content: payload.content ?? "",
          parent_id: payload.parent_id ?? null,
          created_by_id: state.currentUser?.id ?? null,
          ...changedNow(),
        });
        state.pages.push(created);
        return created;
      },
      update: async (hubId, pageId, payload) => {
        const target = page(hubId, pageId);
        Object.assign(target, payload, changedNow());
        return target;
      },
      remove: async (hubId, pageId) => {
        state.deletedPages[page(hubId, pageId).id] = fakeDeletedPage({
          deleted_by: state.currentUser ? briefOf(state.currentUser) : null,
        });
      },
      versions: async (hubId, pageId) => (page(hubId, pageId), state.versions.filter((v) => v.page_id === pageId)),
      restoreVersion: async (hubId, pageId, versionId) => {
        const target = page(hubId, pageId);
        const version = state.versions.find((v) => v.id === versionId) ?? raise(notFound("Version"));
        Object.assign(target, { title: version.title, content: version.content }, changedNow());
        return target;
      },
      tryAgain: async (_hubId, pageId, versionId) =>
        queued(state.versions.find((v) => v.id === versionId && v.page_id === pageId) ?? raise(notFound("Version"))),
    },
    deletedPages: {
      list: async (hubId) =>
        Object.keys(state.deletedPages)
          .map((id) => state.pages.find((p) => p.id === id && p.hub_id === hubId))
          .filter((p) => p !== undefined)
          .map((p) => {
            const { content: _content, attachments: _attachments, child_pages: _childPages, ...entry } = readOf(p);
            return entry;
          }),
      get: async (hubId, pageId) => readOf(deletedPage(hubId, pageId)),
      restore: async (hubId, pageId) => {
        const target = deletedPage(hubId, pageId);
        delete state.deletedPages[target.id];
        return target;
      },
    },
    gapReport: {
      read: async (hubId) => [...(state.gapReports[hubId] ?? [])],
    },
    questionRecords: {
      list: async (hubId) => {
        const records = state.questionRecords[hubId] ?? [];
        return { records: structuredClone(records), page: 1, pages: 1, total: records.length };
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
        state.attachmentVersions[created.id] = [
          {
            id: nextId("attachment-version"),
            version_number: 1,
            file_size: file.size,
            uploaded_by_name: state.currentUser ? displayName(state.currentUser) : null,
            created_at: at,
            is_current: true,
            index_status: null,
          },
        ];
        state.attachmentBytes[attachmentBytesKey(created.id, 1)] = bytes;
        return created;
      },
      list: async (_hubId, pageId) =>
        state.attachments
          .filter((a) => a.page_id === pageId),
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
        hubs: state.hubs
          .map((h) => ({ id: h.id, name: h.name, ...NOTHING_WAITING, ...state.indexing[h.id] })),
        delayed_too_long: state.delayedTooLong,
        delay_notice_minutes: 15,
      }),
      hurry: async () => ({ hurried: state.hurried }),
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
      register: async ({ access_key, ...provider }) => {
        const registered = fakeProvider({ ...provider, address: provider.address ?? null, access_key_set: !!access_key });
        state.providers.push(registered);
        return structuredClone(registered);
      },
      change: async (name, change) => {
        const provider = providerNamed(name);
        if (change.address !== undefined) provider.address = change.address;
        if (change.access_key !== undefined) provider.access_key_set = !!change.access_key;
        return structuredClone(provider);
      },
      remove: async (name) => {
        providerNamed(name);
        state.providers = state.providers.filter((p) => p.name !== name);
      },
      addModel: async (name, { name: model, purpose, ...marks }) => {
        const provider = providerNamed(name);
        provider.models.push(fakeProviderModel(model, purpose, marks));
        return { provider: structuredClone(provider), warning: null };
      },
      removeModel: async (name, model, purpose) => {
        const provider = providerNamed(name);
        provider.models = provider.models.filter((m) => m.name !== model || m.purpose !== purpose);
      },
      nameDefault: async (purpose, { provider, name }) => {
        for (const p of state.providers) {
          for (const m of p.models) {
            if (m.purpose === purpose) m.default = p.name === provider && m.name === name;
          }
        }
        return structuredClone(state.providers);
      },
      setLimit: async (which, limit) => {
        const purpose = which === "relevance" ? "reranking" : "verification";
        for (const m of state.providers.flatMap((p) => p.models)) {
          if (m.purpose === purpose) m.limit = limit;
        }
        return structuredClone(state.providers);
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
    sessionTimes: {
      get: async () => ({ ...state.sessionTimes }),
      set: async (times) => {
        state.sessionTimes = { ...times };
        return { ...state.sessionTimes };
      },
    },
    attachmentLimits: {
      get: async () => ({ ...state.attachmentLimits }),
      set: async (limits) => {
        state.attachmentLimits = { ...limits };
        return { ...state.attachmentLimits };
      },
    },
    indexingSettings: {
      get: async () => ({ ...state.indexingSettings }),
      set: async (settings) => {
        state.indexingSettings = { ...settings };
        return { ...state.indexingSettings };
      },
    },
    assistant: {
      get: async () => ({ ...state.assistant }),
      set: async (settings) => {
        state.assistant = { ...settings };
        return { ...state.assistant };
      },
    },
    usageLimits: {
      get: async () => ({ ...state.usageLimits }),
      set: async (limits) => {
        state.usageLimits = { ...limits };
        return { ...state.usageLimits };
      },
    },
    lockout: {
      get: async () => ({ ...state.lockout }),
      set: async (lockout) => ({ ...(state.lockout = { ...lockout }) }),
    },
    passwordRule: {
      get: async () => ({ ...state.passwordRule }),
      set: async (rule) => ({ ...(state.passwordRule = { ...rule }) }),
    },
    requestLimit: {
      get: async () => ({ ...state.requestLimit }),
      set: async (limit) => ({ ...(state.requestLimit = { ...limit }) }),
    },
    linkInterval: {
      get: async () => ({ ...state.linkInterval }),
      set: async (interval) => ({ ...(state.linkInterval = { ...interval }) }),
    },
    mailSettings: {
      get: async () => ({ ...state.mailSettings }),
      set: async ({ password, ...settings }) => {
        const password_set = password === undefined ? state.mailSettings.password_set : password !== null;
        state.mailSettings = { ...settings, password_set };
        return { ...state.mailSettings };
      },
      sendTestMail: async () => ({ ...state.testMail }),
    },
    securityEvents: {
      list: async () => ({
        events: structuredClone(state.securityEvents),
        page: 1,
        pages: 1,
        total: state.securityEvents.length,
      }),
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
        });
        state.invitations.push(created);
        return created;
      },
      list: async () => [...state.invitations],
      resend: async (invitationId) =>
        Object.assign(invitation(invitationId), { invited_by: state.currentUser ? briefOf(state.currentUser) : null }),
      revoke: async (invitationId) => {
        state.invitations = state.invitations.filter((i) => i !== invitation(invitationId));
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
