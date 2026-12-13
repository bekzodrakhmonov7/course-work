"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Icon } from "@/components/ui/icon";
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

  const archived = isArchived(hub);

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Chat" },
        ]}
        // The chat with no session in its address is the new one. Offered from a chat session only, and only in a
        // hub that takes questions.
        actions={
          chat.sessionId && !archived && !hub.without_embedding_model ? (
            <Link
              href={`/hubs/${hubId}/chat`}
              className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line-strong bg-surface px-2.5 text-sm font-medium text-fg transition-colors hover:bg-surface-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              <Icon name="add" className="text-[16px]" />
              New chat
            </Link>
          ) : undefined
        }
      />
      <div className="flex-1 min-h-0">
        <ChatPanel
          messages={chat.messages}
          status={chat.status}
          streamingId={chat.streamingId}
          error={chat.error}
          errorLocation={chat.errorLocation}
          onSend={chat.send}
          hubName={hub.name}
          archived={archived}
          withoutEmbeddingModel={hub.without_embedding_model}
          aiNotice={aiNotice}
          questionMaxChars={questionMaxChars}
          policy={hub.policy}
        />
      </div>
    </>
  );
}
