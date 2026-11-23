"use client";

import { useEffect, useRef, useState } from "react";
import type { ChatMessagePublic, ModelPolicy, ProviderLocation } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { MarkdownRenderer } from "@/components/markdown-renderer";
import { WHERE_QUESTIONS_GO, modelLabel, whereTheQuestionWent } from "@/lib/models";
import { isBusy, type ChatStatus } from "./chat-session";
import { isAnswer, isUserMessage } from "./chat-messages";
import { SourceLinks, sourceNumberLinks } from "./source-links";
import { AiNoticePanel } from "./ai-notice";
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
  /** The hub is archived: the messages are shown, and in place of the question box it says so. */
  archived?: boolean;
  /** The hub is without its embedding model: as when archived, with a note that its search is unavailable and that
   * a system administrator can restore it. */
  withoutEmbeddingModel?: boolean;
  /**
   * The user's AI notice: while it is due it is shown over the question box, which stays disabled until it is
   * acknowledged. Without it the box takes questions.
   */
  aiNotice?: AiNoticeHandle;
  /** The longest question, in characters, as the installation sets it; null while it is not known, and then the box
   * blocks nothing. */
  questionMaxChars?: number | null;
  /** The hub's model policy, said under the question box: whether its questions may leave the organisation. */
  policy?: ModelPolicy;
}

/** Under an answer that names no passage, which has no sources. */
const NAMES_NO_PASSAGE = "This answer names no passage of the hub, so it may not come from the hub's documentation.";

function AssistantAvatar() {
  return (
    <div className="w-8 h-8 bg-[#2563EB] rounded-lg flex items-center justify-center shrink-0">
      <Icon name="auto_awesome" className="text-[16px] text-white" />
    </div>
  );
}

function TypingDots() {
  return (
    <div className="flex gap-1">
      {[0, 150, 300].map((delay) => (
        <div
          key={delay}
          className="w-2 h-2 bg-[#94A3B8] rounded-full animate-bounce"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </div>
  );
}

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center">
      <div className="w-16 h-16 bg-[#EFF6FF] rounded-2xl flex items-center justify-center mb-4">
        <Icon name="auto_awesome" className="text-[28px] text-[#2563EB]" />
      </div>
      <h2 className="text-xl font-semibold text-[#0F172A] mb-2">How can I help you today?</h2>
      <p className="text-sm text-[#64748B] max-w-md">
        Ask me anything about your knowledge base. I can search through your pages and attachments to find relevant
        information.
      </p>
    </div>
  );
}

/** What a hub that takes no question shows where no chat session is open: nothing invites a question. */
function ClosedEmptyState({ icon }: { icon: string }) {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center">
      <div className="w-16 h-16 bg-[#F1F5F9] rounded-2xl flex items-center justify-center mb-4">
        <Icon name={icon} className="text-[28px] text-[#64748B]" />
      </div>
      <p className="text-sm text-[#64748B] max-w-md">Your earlier chats in this hub are still here to read.</p>
    </div>
  );
}

/**
 * An answer's bubble: typing dots until the first token, a cursor while it streams, markdown once done, with the
 * passage numbers of an answer read for them as links to its sources, its invented ones set apart.
 */
function AnswerBody({ message, streaming }: { message: ChatMessagePublic; streaming: boolean }) {
  if (!streaming) {
    if (message.grounded == null || !message.sources) return <MarkdownRenderer content={message.content} />;
    const { remarkPlugin, components } = sourceNumberLinks(message.sources);
    return <MarkdownRenderer content={message.content} remarkPlugins={[remarkPlugin]} components={components} />;
  }
  if (!message.content) return <TypingDots />;
  return (
    <div className="whitespace-pre-wrap break-words">
      {message.content}
      <span className="inline-block w-[2px] h-[1em] bg-[#2563EB] ml-0.5 align-middle animate-pulse" />
    </div>
  );
}

/**
 * The messages of one chat session, the sources each answer cited, the error banner
 * and the input. Presentational: the state comes from `useChatSession`.
 */
export function ChatPanel({
  messages,
  status,
  streamingId,
  error,
  errorLocation = null,
  onSend,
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
  const { user } = useAuth();
  const [input, setInput] = useState("");
  const [noticeReopened, setNoticeReopened] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const busy = isBusy(status);
  const mayAsk = aiNotice?.mayAsk ?? true;
  const length = charactersOf(input.trim());
  const tooLong = questionMaxChars !== null && length > questionMaxChars;
  const initial = user?.full_name?.[0]?.toUpperCase() || user?.email?.[0]?.toUpperCase() || "U";

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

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

  return (
    <div className="flex flex-col h-full bg-[#F8FAFC]">
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {status === "loading" && (
          <div className="flex items-center justify-center h-full">
            <Spinner className="h-8 w-8" />
          </div>
        )}
        {status !== "loading" &&
          messages.length === 0 &&
          (closedNote ? <ClosedEmptyState icon={archived ? "inventory_2" : "build"} /> : <EmptyState />)}

        <div className="max-w-3xl mx-auto space-y-6">
          {messages.map((msg) => (
            <div key={msg.id} className={`flex gap-4 ${isUserMessage(msg) ? "justify-end" : "justify-start"}`}>
              {isAnswer(msg) && <AssistantAvatar />}
              <div className={`max-w-[80%] ${isUserMessage(msg) ? "" : "w-full"}`}>
                <div
                  className={`rounded-2xl px-5 py-3 text-sm leading-relaxed ${
                    isUserMessage(msg)
                      ? "bg-[#2563EB] text-white"
                      : "bg-white border border-[#E2E8F0] text-[#1E293B] chat-markdown"
                  }`}
                >
                  {isAnswer(msg) ? <AnswerBody message={msg} streaming={msg.id === streamingId} /> : msg.content}
                </div>
                {isAnswer(msg) && msg.sources && msg.sources.length > 0 && <SourceLinks sources={msg.sources} />}
                {isAnswer(msg) && msg.grounded === false && (
                  <p className="text-xs text-[#64748B] mt-2">{NAMES_NO_PASSAGE}</p>
                )}
                {isAnswer(msg) && msg.model && <p className="text-xs text-[#64748B] mt-2">{modelLabel(msg.model)}</p>}
              </div>
              {isUserMessage(msg) && (
                <div className="w-8 h-8 bg-[#F1F4FF] rounded-lg flex items-center justify-center shrink-0">
                  <span className="text-xs font-semibold text-[#2563EB]">{initial}</span>
                </div>
              )}
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {error && (
        <div className="border-t border-[#E2E8F0] px-6 py-3 shrink-0">
          <div className="max-w-3xl mx-auto">
            <ErrorBanner message={error} />
            {errorLocation && <p className="text-xs text-[#64748B] mt-2">{whereTheQuestionWent(errorLocation)}</p>}
          </div>
        </div>
      )}

      <div className="bg-white border-t border-[#E2E8F0] px-6 py-4 shrink-0">
        {closedNote ? (
          <p role="status" className="max-w-3xl mx-auto text-sm text-[#64748B] text-center">
            {closedNote}
          </p>
        ) : (
          <form onSubmit={handleSubmit} className="max-w-3xl mx-auto">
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
            {aiNotice?.due && (
              <AiNoticePanel
                notice={aiNotice.due}
                onAcknowledge={() => void aiNotice.acknowledge()}
                acknowledging={aiNotice.acknowledging}
                error={aiNotice.error}
              />
            )}
            {!aiNotice?.due && noticeReopened && aiNotice?.notice && (
              <AiNoticePanel notice={aiNotice.notice} onClose={() => setNoticeReopened(false)} />
            )}
            <div className="relative">
              <textarea
                disabled={!mayAsk}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask anything..."
                rows={1}
                className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl px-4 py-3 pr-12 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 focus:border-[#2563EB] resize-none disabled:cursor-not-allowed disabled:opacity-60"
                style={{ minHeight: "48px", maxHeight: "200px" }}
              />
              <button
                type="submit"
                aria-label="Send"
                disabled={!input.trim() || busy || !mayAsk || tooLong}
                className="absolute right-2 bottom-2 p-2 bg-[#2563EB] text-white rounded-lg hover:bg-[#1D4ED8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <Icon name="arrow_upward" className="text-[16px]" />
              </button>
            </div>
            {questionMaxChars !== null && length * 10 >= questionMaxChars * COUNTED_FROM_TENTHS && (
              <p className={`text-xs mt-1 text-right ${tooLong ? "text-[#DC2626]" : "text-[#475569]"}`}>
                {tooLong && `A question can be at most ${questionMaxChars.toLocaleString("en-US")} characters long. `}
                <span>{`${length.toLocaleString("en-US")} / ${questionMaxChars.toLocaleString("en-US")}`}</span>
              </p>
            )}
            {/* Only once the notice is known to be acknowledged: not while it is read, nor in place of it. */}
            {(!aiNotice || aiNotice.notice?.acknowledged) && (
              <p className="text-xs text-[#475569] mt-2 text-center">
                AI answers may be wrong · Your questions are recorded
                {policy && ` · ${WHERE_QUESTIONS_GO[policy]}`}
                {aiNotice?.notice && (
                  <>
                    {" · "}
                    <button
                      type="button"
                      onClick={() => setNoticeReopened(true)}
                      className="font-medium text-[#2563EB] hover:underline"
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
  );
}
