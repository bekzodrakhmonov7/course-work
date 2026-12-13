"use client";

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { ChatMessagePublic, ModelPolicy, ProviderLocation } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { MarkdownRenderer } from "@/components/markdown-renderer";
import { WHERE_QUESTIONS_GO, whereTheQuestionWent, writtenBy } from "@/lib/models";
import { isBusy, type ChatStatus } from "./chat-session";
import { isUserMessage } from "./chat-messages";
import { SourceLinks, sourceNumberLinks } from "./source-links";
import { AnswerParts } from "./answer-parts";
import { AiNoticeCard, AiNoticeModal } from "./ai-notice";
import type { AiNoticeHandle } from "./use-ai-notice";

/** From what tenths of the longest question the question box counts its characters: 1,800 of 2,000. */
const COUNTED_FROM_TENTHS = 9;

/** The characters of a question as the server counts them: code points, not UTF-16 units. */
const charactersOf = (text: string) => [...text].length;

export interface ChatPanelProps {
  messages: ChatMessagePublic[];
  status: ChatStatus;
  /** Id of the answer still arriving, or null. */
  streamingId: string | null;
  error: string | null;
  /** Where the question went, said under an error that left no partial answer to label. */
  errorLocation?: ProviderLocation | null;
  /** Sends a question; when it resolves `false` the question was not sent and goes back in the box. */
  onSend: (content: string) => void | Promise<boolean>;
  /** The hub's name, which the empty chat invites questions about. */
  hubName?: string;
  /** The hub is archived: the messages are shown, and in place of the question box it says so. */
  archived?: boolean;
  /** The hub is without its embedding model: as when archived, with a note that its search is unavailable and that
   * a system administrator can restore it. */
  withoutEmbeddingModel?: boolean;
  /**
   * The user's AI notice: while it is due it is shown as a card in the conversation, after the last message, and the
   * question box stays disabled, saying it is locked, until it is acknowledged. Without it the box takes questions.
   */
  aiNotice?: AiNoticeHandle;
  /** The longest question, in characters, as the installation sets it; null while it is not known, and then the box
   * blocks nothing. */
  questionMaxChars?: number | null;
  /** The hub's model policy, said in the question box: whether its questions may leave the organisation. */
  policy?: ModelPolicy;
}

/** Under an answer that names no passage, which has no sources. */
const NAMES_NO_PASSAGE = "This answer names no passage of the hub, so it may not come from the hub's documentation.";

/** The tallest the question box grows before it scrolls, in pixels. */
const BOX_MAX_HEIGHT = 200;

function AssistantAvatar() {
  return (
    <div className="flex size-7 shrink-0 items-center justify-center rounded-md bg-accent-subtle text-accent">
      <Icon name="auto_awesome" className="text-[16px]" />
    </div>
  );
}

/**
 * Whether questions leave the organisation, said with its sign: a lock while they stay on its own servers, a cloud
 * once they may not, so that the lock is never read off a question that left.
 */
function Where({ cloud, className = "gap-1", children }: { cloud: boolean; className?: string; children: ReactNode }) {
  return (
    <span className={`inline-flex min-w-0 items-center ${className}`}>
      <Icon name={cloud ? "cloud" : "lock"} className="shrink-0 text-[14px]" />
      {children}
    </span>
  );
}

/** The chat of a hub before its first question: what it answers from. */
function EmptyState({ hubName }: { hubName?: string }) {
  return (
    <div className="m-auto flex max-w-lg flex-col items-center text-center">
      <div className="mb-4 flex size-10 items-center justify-center rounded-lg bg-accent-subtle text-accent">
        <Icon name="auto_awesome" className="text-[22px]" />
      </div>
      <h2 className="mb-1.5 text-xl font-semibold text-fg">Ask about {hubName ?? "this hub"}</h2>
      <p className="max-w-[480px] text-balance text-sm text-fg-muted">
        Answers come only from this hub&apos;s documentation and quote the pages and attachments they rely on. When the
        documentation does not cover a question, the answer says so.
      </p>
    </div>
  );
}

/** What a hub that takes no question shows where no chat session is open: nothing invites a question. */
function ClosedEmptyState({ icon }: { icon: string }) {
  return (
    <div className="m-auto flex flex-col items-center text-center">
      <div className="mb-4 flex size-10 items-center justify-center rounded-lg bg-surface-muted text-fg-muted">
        <Icon name={icon} className="text-[22px]" />
      </div>
      <p className="max-w-md text-sm text-fg-muted">Your earlier chats in this hub are still here to read.</p>
    </div>
  );
}

/**
 * An answer's text. An answer built from quotes shows each sentence with its quotes, and while it arrives a
 * "checking" placeholder where the next sentence will be. The sentence of "not found" is plain text. An answer stored
 * before answers were built from quotes is markdown, with the passage numbers of an answer read for them as links to
 * its sources, its invented ones set apart.
 */
function AnswerBody({ message, streaming }: { message: ChatMessagePublic; streaming: boolean }) {
  if (message.parts?.length || (streaming && !message.content)) {
    return <AnswerParts parts={message.parts ?? []} streaming={streaming} />;
  }
  const links = message.grounded != null && message.sources ? sourceNumberLinks(message.sources) : null;
  return (
    <div className="chat-markdown">
      {links ? (
        <MarkdownRenderer content={message.content} remarkPlugins={[links.remarkPlugin]} components={links.components} />
      ) : (
        <MarkdownRenderer content={message.content} />
      )}
    </div>
  );
}

/**
 * An answer beside the assistant's avatar, on the page like a document: its text, then its sources and notes, last
 * its model label: which model wrote it, then whether the question left the organisation.
 */
function Answer({ message, streaming }: { message: ChatMessagePublic; streaming: boolean }) {
  const sources = message.sources ?? [];
  const written = message.model && writtenBy(message.model);
  return (
    <div className="flex gap-3">
      <AssistantAvatar />
      <div className="min-w-0 flex-1 pt-[3px] text-base text-fg">
        <AnswerBody message={message} streaming={streaming} />
        {sources.length > 0 && <SourceLinks sources={sources} />}
        {(message.grounded === false || message.model) && (
          <div className="mt-3.5 space-y-1 text-xs text-fg-muted">
            {message.grounded === false && <p>{NAMES_NO_PASSAGE}</p>}
            {message.model && (
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                {written && <span>{written}</span>}
                <Where cloud={message.model.location === "cloud"}>{whereTheQuestionWent(message.model.location)}</Where>
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** A question the user asked, right of the answers. */
function Question({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[80%] whitespace-pre-wrap break-words rounded-lg bg-surface-muted px-3.5 py-2.5 text-base text-fg">
        {content}
      </div>
    </div>
  );
}

/**
 * The messages of one chat session, the sources each answer cited, the AI notice while it is due, the error banner
 * and the question box. Presentational: the state comes from `useChatSession` and `useAiNotice`.
 */
export function ChatPanel({
  messages,
  status,
  streamingId,
  error,
  errorLocation = null,
  onSend,
  hubName,
  archived = false,
  withoutEmbeddingModel = false,
  aiNotice,
  questionMaxChars = null,
  policy,
}: ChatPanelProps) {
  // The archive is said first, as the server refuses for it first.
  const closedNote = archived
    ? "This hub is archived. No new question can be asked in it."
    : withoutEmbeddingModel
      ? "This hub's search is unavailable, so no question can be asked in it now. A system administrator can restore it."
      : null;
  const [input, setInput] = useState("");
  const [noticeReopened, setNoticeReopened] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);
  const wasDue = useRef(false);
  const busy = isBusy(status);
  const mayAsk = aiNotice?.mayAsk ?? true;
  // A hub that takes no question has no use for the notice.
  const due = closedNote ? null : (aiNotice?.due ?? null);
  const length = charactersOf(input.trim());
  const tooLong = questionMaxChars !== null && length > questionMaxChars;
  // Only while the notice's card is shown, which it is not while the session loads.
  const locked = !!due && status !== "loading";
  // A conversation is read at the width of a page's text; the notice and the invitation to ask are narrower, and
  // the question box keeps to what is over it.
  const column = messages.length === 0 && status !== "loading" ? "max-w-[640px]" : "max-w-[720px]";

  // The line under the question box comes once the notice is read, and takes its height from the conversation: the
  // newest message is brought back into view then too.
  const lineShown = !aiNotice || !!aiNotice.notice?.acknowledged;

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, due, lineShown]);

  // "I understand" takes its card away with the focus on it: the focus goes to the question box, which now takes
  // questions.
  useEffect(() => {
    if (wasDue.current && !due && mayAsk) boxRef.current?.focus();
    wasDue.current = !!due;
  }, [due, mayAsk]);

  // The box grows with its question up to its tallest, then scrolls.
  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, BOX_MAX_HEIGHT)}px`;
  }, [input]);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const content = input.trim();
    if (!content || busy || !mayAsk || tooLong) return;
    setInput("");
    // A refused question stays the person's to send later, unless they have typed another meanwhile.
    void Promise.resolve(onSend(content)).then((sent) => {
      if (sent === false) setInput((typed) => typed || content);
    });
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
    }
  };

  const noticeCard = due && aiNotice && (
    <AiNoticeCard
      notice={due}
      onAcknowledge={() => void aiNotice.acknowledge()}
      acknowledging={aiNotice.acknowledging}
      error={aiNotice.error}
    />
  );

  return (
    <div className="flex h-full flex-col bg-surface">
      <div className="flex-1 overflow-y-auto px-6">
        <div className={`mx-auto flex min-h-full flex-col py-8 ${column}`}>
          {status === "loading" ? (
            <Spinner className="m-auto h-8 w-8" />
          ) : messages.length === 0 ? (
            noticeCard ? (
              <div className="my-auto w-full">{noticeCard}</div>
            ) : closedNote ? (
              <ClosedEmptyState icon={archived ? "inventory_2" : "build"} />
            ) : (
              <EmptyState hubName={hubName} />
            )
          ) : (
            <div className="space-y-7">
              {messages.map((msg) =>
                isUserMessage(msg) ? (
                  <Question key={msg.id} content={msg.content} />
                ) : (
                  <Answer key={msg.id} message={msg} streaming={msg.id === streamingId} />
                )
              )}
              {noticeCard && <div className="pt-2">{noticeCard}</div>}
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* The conversation fades out under the question box rather than being cut at its edge. */}
      <div className="relative shrink-0 px-6 pb-4 pt-2 before:pointer-events-none before:absolute before:inset-x-0 before:-top-6 before:h-6 before:bg-linear-to-t before:from-surface before:to-transparent">
        <div className={`mx-auto ${column}`}>
          {error && (
            <div className="mb-3">
              <ErrorBanner message={error} />
              {errorLocation && (
                <p className="mt-1.5 text-xs text-fg-muted">
                  <Where cloud={errorLocation === "cloud"}>{whereTheQuestionWent(errorLocation)}</Where>
                </p>
              )}
            </div>
          )}
          {closedNote ? (
            <div className="flex items-center justify-center gap-2 rounded-lg border border-line bg-surface-subtle px-4 py-3 text-fg-muted">
              <Icon name={archived ? "inventory_2" : "build"} className="text-[16px]" />
              <p role="status" className="text-sm">
                {closedNote}
              </p>
            </div>
          ) : (
            <form onSubmit={handleSubmit}>
              {aiNotice?.readFailed && (
                <div role="alert" className="mb-3">
                  <ErrorBanner
                    message="Could not load the AI notice, so no question can be asked yet."
                    action={
                      <Button size="sm" variant="secondary" type="button" onClick={aiNotice.reread}>
                        Try again
                      </Button>
                    }
                  />
                </div>
              )}
              {/* One box: the question, and under it in the same border where it goes, its length and Send. */}
              <div
                className={
                  mayAsk
                    ? "rounded-lg border border-line-strong bg-surface transition-colors has-[textarea:focus]:border-accent has-[textarea:focus]:ring-3 has-[textarea:focus]:ring-accent/15"
                    : "rounded-lg border border-line bg-surface-subtle"
                }
              >
                <textarea
                  ref={boxRef}
                  aria-label="Question"
                  disabled={!mayAsk}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder={locked ? "Read the notice above to start asking" : `Ask about ${hubName ?? "this hub"}`}
                  rows={1}
                  style={{ maxHeight: BOX_MAX_HEIGHT }}
                  className="block min-h-[46px] w-full resize-none rounded-lg bg-transparent px-3.5 pb-0.5 pt-3 text-base text-fg placeholder:text-fg-subtle focus:outline-none disabled:cursor-not-allowed"
                />
                <div className="flex items-center gap-2 pb-2 pl-3.5 pr-2 pt-1">
                  <p className={`flex min-w-0 flex-1 text-xs ${tooLong ? "text-danger" : "text-fg-muted"}`}>
                    {tooLong ? (
                      `A question can be at most ${questionMaxChars.toLocaleString("en-US")} characters long.`
                    ) : locked ? (
                      <Where cloud={false} className="gap-1.5">
                        Locked until you have read the notice
                      </Where>
                    ) : (
                      policy && (
                        <Where cloud={policy === "any_configured_provider"} className="gap-1.5">
                          {WHERE_QUESTIONS_GO[policy]}
                        </Where>
                      )
                    )}
                  </p>
                  {questionMaxChars !== null && length * 10 >= questionMaxChars * COUNTED_FROM_TENTHS && (
                    <span className={`shrink-0 text-xs tabular-nums ${tooLong ? "text-danger" : "text-fg-muted"}`}>
                      {`${length.toLocaleString("en-US")} / ${questionMaxChars.toLocaleString("en-US")}`}
                    </span>
                  )}
                  <button
                    type="submit"
                    aria-label="Send"
                    disabled={!input.trim() || busy || !mayAsk || tooLong}
                    className="flex size-8 shrink-0 items-center justify-center rounded-md bg-accent text-on-accent transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:bg-surface-muted disabled:text-fg-subtle"
                  >
                    <Icon name="arrow_upward" className="text-[18px]" />
                  </button>
                </div>
              </div>
              {/* Only once the notice is known to be acknowledged: not while it is read, nor in place of it. */}
              {lineShown && (
                <p className="mt-2 text-center text-xs text-fg-muted">
                  AI answers may be wrong · Your questions are recorded
                  {aiNotice?.notice && (
                    <>
                      {" · "}
                      <button
                        type="button"
                        onClick={() => setNoticeReopened(true)}
                        className="rounded-sm text-accent hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                      >
                        Details
                      </button>
                    </>
                  )}
                </p>
              )}
            </form>
          )}
        </div>
      </div>

      {aiNotice?.notice && !aiNotice.due && (
        <AiNoticeModal notice={aiNotice.notice} isOpen={noticeReopened} onClose={() => setNoticeReopened(false)} />
      )}
    </div>
  );
}
