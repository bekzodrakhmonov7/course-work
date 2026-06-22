"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ChatMessagePublic,
  ChatSessionPublic,
  ChatSource,
  ChatStreamEvent,
  createChatSession,
  sendChatMessage,
  getChatSession,
  downloadAttachment as downloadAttachmentApi,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Icon } from "@/components/ui/icon";
import { MarkdownRenderer } from "@/components/markdown-renderer";

interface ChatPanelProps {
  hubId?: string;
  headerTitle?: string;
  initialSessionId?: string | null;
  hideHeader?: boolean;
}

function dedupeSources(sources: ChatSource[]): ChatSource[] {
  const seen = new Set<string>();
  return sources.filter((s) => {
    const key = s.attachment_id
      ? `attachment:${s.attachment_id}`
      : `page:${s.page_id}:${s.chunk_id}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function buildTextFragment(content: string): string {
  const raw = content.slice(0, 100).trim();
  if (!raw) return "";
  const lastSpace = raw.lastIndexOf(" ");
  const snippet = lastSpace > 50 ? raw.slice(0, lastSpace) : raw;
  return `#:~:text=${encodeURIComponent(snippet)}`;
}

async function downloadAttachment(
  hubId: string,
  pageId: string,
  attachmentId: string,
  filename: string,
  token: string
) {
  try {
    const blob = await downloadAttachmentApi(hubId, pageId, attachmentId, token);
    const blobUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = blobUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(blobUrl);
  } catch (err) {
    console.error("Failed to download attachment:", err);
  }
}

function SourceLinks({
  sources,
  token,
}: {
  sources: ChatSource[] | null;
  token: string;
}) {
  if (!sources || sources.length === 0) return null;
  const unique = dedupeSources(sources);

  return (
    <div className="flex flex-wrap gap-2 mt-3">
      {unique.map((source) => {
        if (source.source_type === "attachment" && source.attachment_id) {
          return (
            <button
              key={`attachment-${source.attachment_id}`}
              onClick={() =>
                downloadAttachment(
                  source.hub_id,
                  source.page_id,
                  source.attachment_id!,
                  source.title,
                  token
                )
              }
              className="inline-flex items-center gap-1.5 bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB] text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors cursor-pointer"
            >
              <Icon name="attach_file" className="text-[13px]" />
              {source.title}
            </button>
          );
        }
        return (
          <Link
            key={`page-${source.page_id}-${source.chunk_id}`}
            href={`/hubs/${source.hub_id}/pages/${source.page_id}${buildTextFragment(source.content)}`}
            className="inline-flex items-center gap-1.5 bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB] text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors"
          >
            <Icon name="description" className="text-[13px]" />
            {source.title}
          </Link>
        );
      })}
    </div>
  );
}

export function ChatPanel({ hubId, headerTitle, initialSessionId, hideHeader }: ChatPanelProps) {
  const { token, user } = useAuth();
  const [activeSessionId, setActiveSessionId] = useState<string | null>(initialSessionId ?? null);
  const [messages, setMessages] = useState<ChatMessagePublic[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [streamingId, setStreamingId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const pendingSourcesRef = useRef<ChatSource[] | null>(null);

  // Load existing session messages on mount if initialSessionId is provided
  useEffect(() => {
    if (!token || !initialSessionId) return;
    getChatSession(initialSessionId, token)
      .then((data) => {
        setMessages(data.messages);
      })
      .catch(() => {});
  }, [token, initialSessionId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !input.trim() || loading) return;

    const content = input.trim();
    setInput("");
    setLoading(true);
    setError(null);
    pendingSourcesRef.current = null;

    const optimisticUserMsg: ChatMessagePublic = {
      id: `temp-${Date.now()}`,
      session_id: activeSessionId || "",
      role: "user",
      content,
      sources: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    let sessionId = activeSessionId;
    try {
      if (!sessionId) {
        const session = await createChatSession(
          { title: content.slice(0, 100), hub_id: hubId || null },
          token
        );
        sessionId = session.id;
        setActiveSessionId(sessionId);
      }

      let assistantContent = "";
      let assistantMsgId: string | null = null;
      let currentSources: ChatSource[] | null = null;

      await sendChatMessage(
        sessionId,
        { content },
        token,
        (event: ChatStreamEvent) => {
          if (event.type === "sources") {
            currentSources = event.sources || null;
            pendingSourcesRef.current = currentSources;
          } else if (event.type === "token") {
            if (!assistantMsgId) {
              assistantMsgId = `streaming-${Date.now()}`;
              setStreamingId(assistantMsgId);
            }
            assistantContent += event.content || "";
            setMessages((prev) => {
              const last = prev[prev.length - 1];
              if (last && last.role === "assistant") {
                return [
                  ...prev.slice(0, -1),
                  {
                    ...last,
                    content: assistantContent,
                    sources: currentSources ?? last.sources,
                  },
                ];
              }
              return [
                ...prev,
                {
                  id: assistantMsgId || `streaming-${Date.now()}`,
                  session_id: sessionId || "",
                  role: "assistant",
                  content: assistantContent,
                  sources: currentSources,
                  created_at: new Date().toISOString(),
                  updated_at: new Date().toISOString(),
                },
              ];
            });
          } else if (event.type === "done") {
            setStreamingId(null);
            setMessages((prev) => {
              const last = prev[prev.length - 1];
              if (last && last.role === "assistant") {
                return [
                  ...prev.slice(0, -1),
                  {
                    ...last,
                    id: event.message_id || last.id,
                    sources: currentSources ?? last.sources,
                  },
                ];
              }
              return prev;
            });
          } else if (event.type === "error") {
            setStreamingId(null);
            setError(event.content || "An error occurred");
          }
        }
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setLoading(false);
      setStreamingId(null);
      pendingSourcesRef.current = null;
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
    }
  };

  return (
    <div className="flex flex-col h-full bg-[#F8FAFC]">
      {/* Header (hidden when used inside WikiLayout which has its own WikiTopbar) */}
      {!hideHeader && (
        <header className="h-12 bg-white border-b border-[#C3C6D7] flex items-center px-6 shrink-0">
          <h1 className="text-base font-semibold text-[#0F172A]">
            {headerTitle || "AI Assistant"}
          </h1>
        </header>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <div className="w-16 h-16 bg-[#EFF6FF] rounded-2xl flex items-center justify-center mb-4">
              <Icon name="auto_awesome" className="text-[28px] text-[#2563EB]" />
            </div>
            <h2 className="text-xl font-semibold text-[#0F172A] mb-2">
              How can I help you today?
            </h2>
            <p className="text-sm text-[#64748B] max-w-md">
              Ask me anything about your knowledge base. I can search through your pages and attachments to find relevant information.
            </p>
          </div>
        )}

        <div className="max-w-3xl mx-auto space-y-6">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex gap-4 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              {msg.role === "assistant" && (
                <div className="w-8 h-8 bg-[#2563EB] rounded-lg flex items-center justify-center shrink-0">
                  <Icon name="auto_awesome" className="text-[16px] text-white" />
                </div>
              )}
              <div
                className={`max-w-[80%] ${
                  msg.role === "user" ? "" : "w-full"
                }`}
              >
                <div
                  className={`rounded-2xl px-5 py-3 text-sm leading-relaxed ${
                    msg.role === "user"
                      ? "bg-[#2563EB] text-white"
                      : "bg-white border border-[#E2E8F0] text-[#1E293B] chat-markdown"
                  }`}
                >
                  {msg.role === "assistant" ? (
                    streamingId === msg.id ? (
                      <div className="whitespace-pre-wrap break-words">
                        {msg.content}
                        <span className="inline-block w-[2px] h-[1em] bg-[#2563EB] ml-0.5 align-middle animate-pulse" />
                      </div>
                    ) : (
                      <MarkdownRenderer content={msg.content} />
                    )
                  ) : (
                    msg.content
                  )}
                </div>
                {msg.role === "assistant" && msg.sources && msg.sources.length > 0 && (
                  <SourceLinks sources={msg.sources} token={token || ""} />
                )}
              </div>
              {msg.role === "user" && (
                <div className="w-8 h-8 bg-[#F1F4FF] rounded-lg flex items-center justify-center shrink-0">
                  <span className="text-xs font-semibold text-[#2563EB]">
                    {user?.full_name?.[0]?.toUpperCase() || user?.email?.[0]?.toUpperCase() || "U"}
                  </span>
                </div>
              )}
            </div>
          ))}
          {loading && messages[messages.length - 1]?.role !== "assistant" && (
            <div className="flex gap-4">
              <div className="w-8 h-8 bg-[#2563EB] rounded-lg flex items-center justify-center shrink-0">
                <Icon name="auto_awesome" className="text-[16px] text-white" />
              </div>
              <div className="bg-white border border-[#E2E8F0] rounded-2xl px-5 py-3">
                <div className="flex gap-1">
                  <div className="w-2 h-2 bg-[#94A3B8] rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                  <div className="w-2 h-2 bg-[#94A3B8] rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                  <div className="w-2 h-2 bg-[#94A3B8] rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="bg-red-50 border-t border-red-100 px-6 py-3 shrink-0">
          <div className="max-w-3xl mx-auto flex items-center gap-2 text-sm text-red-600">
            <Icon name="error" className="text-[16px]" />
            {error}
          </div>
        </div>
      )}

      {/* Input */}
      <div className="bg-white border-t border-[#E2E8F0] px-6 py-4 shrink-0">
        <form onSubmit={handleSubmit} className="max-w-3xl mx-auto">
          <div className="relative">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask anything..."
              rows={1}
              className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl px-4 py-3 pr-12 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 focus:border-[#2563EB] resize-none"
              style={{ minHeight: "48px", maxHeight: "200px" }}
            />
            <button
              type="submit"
              disabled={!input.trim() || loading}
              className="absolute right-2 bottom-2 p-2 bg-[#2563EB] text-white rounded-lg hover:bg-[#1D4ED8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              <Icon name="arrow_upward" className="text-[16px]" />
            </button>
          </div>
          <p className="text-[11px] text-[#94A3B8] mt-2 text-center">
            AI responses are generated based on your knowledge base. Always verify important information.
          </p>
        </form>
      </div>
    </div>
  );
}
