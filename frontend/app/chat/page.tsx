"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { ChatPanel } from "@/components/chat-panel";

function ChatPageContent() {
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");

  return (
    <WikiLayout>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Chat" },
        ]}
      />
      <div className="flex-1 min-h-0">
        <ChatPanel hideHeader initialSessionId={sessionId} />
      </div>
    </WikiLayout>
  );
}

export default function ChatPage() {
  return (
    <Suspense fallback={null}>
      <ChatPageContent />
    </Suspense>
  );
}
