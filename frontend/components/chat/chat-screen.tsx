"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useActiveHub, WikiTopbar } from "@/components/shell";
import { AI_NOTICE_NOT_ACKNOWLEDGED, isApiError } from "@/lib/api";
import { isArchived } from "@/lib/permissions";
import { ChatPanel } from "./chat-panel";
import { useChatSession } from "./use-chat-session";
import { useAiNotice } from "./use-ai-notice";
import { useQuestionMaxChars } from "./use-chat-limits";

/** The server's refusal of a question, and the note an answer stops with, in a hub without its embedding model. */
const HUB_WITHOUT_EMBEDDING_MODEL = "The hub's search is unavailable: a system administrator can restore it";

/**
 * The chat page's content, for `/hubs/[hubId]/chat`: a chat exists only inside
 * a hub, below the hub gate. The session comes from `?session=`; when the
 * first send creates one, the URL follows it. Needs a Suspense boundary
 * (useSearchParams).
 */
export function ChatScreen() {
  const { hub, hubId, refreshHub } = useActiveHub();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");

  const aiNotice = useAiNotice();
  const questionMaxChars = useQuestionMaxChars();
  const chat = useChatSession(sessionId, hubId, {
    onSessionCreated: (session) => router.replace(`${pathname}?session=${session.id}`),
    // The notice changed since it was acknowledged (a new version or period): it is shown again, as it is now.
    onSendFailed: (err) => {
      if (isApiError(err) && err.code === AI_NOTICE_NOT_ACKNOWLEDGED) aiNotice.reread();
    },
  });

  // A question refused, or an answer stopped, because the hub lost its embedding model: the note takes the question
  // box's place until the model is available again.
  useEffect(() => {
    if (chat.error === HUB_WITHOUT_EMBEDDING_MODEL) void refreshHub();
  }, [chat.error, refreshHub]);

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Chat" },
        ]}
      />
      <div className="flex-1 min-h-0">
        <ChatPanel
          messages={chat.messages}
          status={chat.status}
          streamingId={chat.streamingId}
          error={chat.error}
          errorLocation={chat.errorLocation}
          onSend={chat.send}
          archived={isArchived(hub)}
          withoutEmbeddingModel={hub.without_embedding_model}
          aiNotice={aiNotice}
          questionMaxChars={questionMaxChars}
          policy={hub.policy}
        />
      </div>
    </>
  );
}
