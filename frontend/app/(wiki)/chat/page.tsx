"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { WikiTopbar } from "@/components/shell";
import { ChatPanel } from "@/components/chat-panel";

function ChatPageContent() {
  const searchParams = useSearchParams();
  const sessionId = searchParams.get("session");

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Chat" },
        ]}
      />
      <div className="flex-1 min-h-0">
        <ChatPanel hideHeader initialSessionId={sessionId} />
      </div>
    </>
  );
}

export default function ChatPage() {
  return (
    <Suspense fallback={null}>
      <ChatPageContent />
    </Suspense>
  );
}
