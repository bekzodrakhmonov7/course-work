"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useActiveHub, WikiTopbar } from "@/components/shell";
import { ChatPanel } from "@/components/chat-panel";

function HubChatPageContent() {
  const { hub } = useActiveHub();
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");

  return (
    <div className="flex flex-col h-full">
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hub.id}` },
          { label: "Chat" },
        ]}
      />
      <div className="flex-1 min-h-0">
        <ChatPanel hubId={hub.id} hideHeader initialSessionId={sessionId} />
      </div>
    </div>
  );
}

export default function HubChatPage() {
  return (
    <Suspense fallback={null}>
      <HubChatPageContent />
    </Suspense>
  );
}
