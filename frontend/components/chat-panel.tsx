"use client";

import { useEffect, useRef, useState } from "react";
import {
  ChatMessagePublic,
  ChatSessionPublic,
  ChatSource,
  ChatStreamEvent,
  createChatSession,
  sendChatMessage,
  getChatSession,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Icon } from "@/components/ui/icon";

interface ChatPanelProps {
  hubId?: string;
  headerTitle?: string;
  initialSessionId?: string | null;
}

export function ChatPanel({ hubId, headerTitle, initialSessionId }: ChatPanelProps) {
  const { token, user } = useAuth();
  const [activeSessionId, setActiveSessionId] = useState<string | null>(initialSessionId ?? null);
  const [messages, setMessages] = useState<ChatMessagePublic[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sources, setSources] = useState<ChatSource[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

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
    setSources(null);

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

      await sendChatMessage(
        sessionId,
        { content },
        token,
        (event: ChatStreamEvent) => {
          if (event.type === "sources") {
            setSources(event.sources || null);
          } else if (event.type === "token") {
            assistantContent += event.content || "";
            setMessages((prev) => {
              const last = prev[prev.length - 1];
              if (last && last.role === "assistant") {
                return [
                  ...prev.slice(0, -1),
                  { ...last, content: assistantContent },
                ];
              }
              return [
                ...prev,
                {
                  id: assistantMsgId || `streaming-${Date.now()}`,
                  session_id: sessionId || "",
                  role: "assistant",
                  content: assistantContent,
                  sources: null,
                  created_at: new Date().toISOString(),
                  updated_at: new Date().toISOString(),
                },
              ];
            });
          } else if (event.type === "done") {
            assistantMsgId = event.message_id || null;
          } else if (event.type === "error") {
            setError(event.content || "An error occurred");
          }
        }
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setLoading(false);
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
      {/* Header */}
      <header className="h-14 bg-white border-b border-[#E2E8F0] flex items-center px-6 shrink-0">
        <h1 className="text-base font-semibold text-[#0F172A]">
          {headerTitle || "AI Assistant"}
        </h1>
      </header>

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
                className={`max-w-[80%] rounded-2xl px-5 py-3 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-[#2563EB] text-white"
                    : "bg-white border border-[#E2E8F0] text-[#1E293B]"
                }`}
              >
                {msg.content}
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

      {/* Sources panel */}
      {sources && sources.length > 0 && (
        <div className="bg-white border-t border-[#E2E8F0] px-6 py-3 shrink-0">
          <div className="max-w-3xl mx-auto">
            <div className="flex items-center gap-2 mb-2">
              <Icon name="source_notes" className="text-[14px] text-[#2563EB]" />
              <span className="text-xs font-medium text-[#2563EB]">Sources</span>
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {sources.map((source, i) => (
                <div
                  key={source.chunk_id}
                  className="shrink-0 bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg px-3 py-2 text-xs max-w-xs"
                >
                  <div className="font-medium text-[#0F172A] mb-1">
                    Source {i + 1} · {source.source_type}
                  </div>
                  <div className="text-[#64748B] line-clamp-2">
                    {source.content}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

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
          <p className="text-xs text-[#94A3B8] mt-2 text-center">
            AI responses are generated based on your knowledge base. Always verify important information.
          </p>
        </form>
      </div>
    </div>
  );
}
