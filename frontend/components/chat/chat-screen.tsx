"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useHub, WikiTopbar } from "@/components/shell";
import { ChatPanel } from "./chat-panel";
import { useChatSession } from "./use-chat-session";

/**
 * The chat page's content, for the global `/chat` route and the hub-scoped
 * `/hubs/[hubId]/chat` route alike. Inside a hub the gate above guarantees
 * the hub is ready, so a ready hub means hub-scoped chat and an idle one
 * means global chat. The session comes from `?session=`; when the first send
 * creates one, the URL follows it. Needs a Suspense boundary (useSearchParams).
 */
export function ChatScreen() {
  const hub = useHub();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");
  const activeHub = hub.status === "ready" ? hub : null;

  const chat = useChatSession(sessionId, activeHub?.hubId ?? null, {
    onSessionCreated: (session) => router.replace(`${pathname}?session=${session.id}`),
  });

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          ...(activeHub ? [{ label: activeHub.hub.name, href: `/hubs/${activeHub.hubId}` }] : []),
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
        />
      </div>
    </>
  );
}
