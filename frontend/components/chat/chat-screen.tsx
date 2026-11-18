"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useActiveHub, WikiTopbar } from "@/components/shell";
import { isArchived } from "@/lib/permissions";
import { ChatPanel } from "./chat-panel";
import { useChatSession } from "./use-chat-session";

/**
 * The chat page's content, for `/hubs/[hubId]/chat`: a chat exists only inside
 * a hub, below the hub gate. The session comes from `?session=`; when the
 * first send creates one, the URL follows it. Needs a Suspense boundary
 * (useSearchParams).
 */
export function ChatScreen() {
  const { hub, hubId } = useActiveHub();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");

  const chat = useChatSession(sessionId, hubId, {
    onSessionCreated: (session) => router.replace(`${pathname}?session=${session.id}`),
  });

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
          onSend={(content) => void chat.send(content)}
          archived={isArchived(hub)}
        />
      </div>
    </>
  );
}
