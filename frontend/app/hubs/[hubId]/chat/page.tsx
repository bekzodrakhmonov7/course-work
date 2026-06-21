"use client";

import { Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { ChatPanel } from "@/components/chat-panel";

function HubChatPageContent() {
  const params = useParams<{ hubId: string }>();
  const searchParams = useSearchParams();
  const hubId = params.hubId;
  const sessionId = searchParams.get("session");

  return (
    <WikiLayout hubId={hubId}>
      <div className="flex flex-col h-full">
        <WikiTopbar
          breadcrumbs={[
            { label: "Home", href: "/dashboard" },
            { label: "Hub", href: `/hubs/${hubId}` },
            { label: "Chat" },
          ]}
        />
        <div className="flex-1 min-h-0">
          <ChatPanel
            hubId={hubId}
            hideHeader
            initialSessionId={sessionId}
          />
        </div>
      </div>
    </WikiLayout>
  );
}

export default function HubChatPage() {
  return (
    <Suspense fallback={null}>
      <HubChatPageContent />
    </Suspense>
  );
}
