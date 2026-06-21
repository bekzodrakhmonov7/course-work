"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ChatSessionPublic,
  createChatSession,
  deleteChatSession,
  getChatSession,
  listChatSessions,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Icon } from "@/components/ui/icon";
import { ChatPanel } from "@/components/chat-panel";

function timeAgo(dateStr: string): string {
  const seconds = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export default function ChatPage() {
  const { token, user } = useAuth();
  const router = useRouter();
  const [sessions, setSessions] = useState<ChatSessionPublic[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      router.push("/login");
      return;
    }
    loadSessions();
  }, [token]);

  async function loadSessions() {
    if (!token) return;
    try {
      const data = await listChatSessions(token);
      setSessions(data);
    } catch (err) {
      console.error("Failed to load sessions:", err);
    }
  }

  async function selectSession(sessionId: string) {
    setActiveSessionId(sessionId);
  }

  async function handleNewSession() {
    if (!token) return;
    try {
      const session = await createChatSession({}, token);
      setSessions((prev) => [session, ...prev]);
      setActiveSessionId(session.id);
    } catch (err) {
      console.error("Failed to create session:", err);
    }
  }

  async function handleDeleteSession(sessionId: string, e: React.MouseEvent) {
    e.stopPropagation();
    if (!token) return;
    try {
      await deleteChatSession(sessionId, token);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (activeSessionId === sessionId) {
        setActiveSessionId(null);
      }
    } catch (err) {
      console.error("Failed to delete session:", err);
    }
  }

  if (!token) {
    return null;
  }

  return (
    <div className="flex h-screen bg-[#F8FAFC]">
      {/* Sessions Sidebar */}
      <aside className="w-64 bg-white border-r border-[#E2E8F0] flex flex-col">
        <div className="p-4 border-b border-[#E2E8F0]">
          <button
            onClick={handleNewSession}
            className="w-full flex items-center justify-center gap-2 bg-[#2563EB] text-white px-4 py-2.5 rounded-lg text-sm font-medium hover:bg-[#1D4ED8] transition-colors"
          >
            <Icon name="add" className="text-[18px]" />
            New chat
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {sessions.map((session) => (
            <div
              key={session.id}
              onClick={() => selectSession(session.id)}
              className={`group flex items-center justify-between px-3 py-2.5 rounded-lg cursor-pointer text-sm transition-colors ${
                activeSessionId === session.id
                  ? "bg-[#EFF6FF] text-[#2563EB]"
                  : "text-[#1E293B] hover:bg-[#F1F5F9]"
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <Icon
                  name="chat_bubble"
                  className={`text-[16px] shrink-0 ${
                    activeSessionId === session.id ? "text-[#2563EB]" : "text-[#94A3B8]"
                  }`}
                />
                <span className="truncate">
                  {session.title || "New chat"}
                </span>
              </div>
              <button
                onClick={(e) => handleDeleteSession(session.id, e)}
                className="opacity-0 group-hover:opacity-100 p-1 hover:bg-[#E2E8F0] rounded transition-opacity"
              >
                <Icon name="delete" className="text-[14px] text-[#94A3B8]" />
              </button>
            </div>
          ))}
          {sessions.length === 0 && (
            <div className="text-center text-sm text-[#94A3B8] py-8">
              No chats yet
            </div>
          )}
        </div>
      </aside>

      {/* Main Chat Area */}
      <main className="flex-1 flex flex-col min-w-0">
        <ChatPanel
          headerTitle={
            activeSessionId
              ? sessions.find((s) => s.id === activeSessionId)?.title || "Chat"
              : "AI Assistant"
          }
          initialSessionId={activeSessionId}
        />
      </main>
    </div>
  );
}
