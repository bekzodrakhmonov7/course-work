"use client";

import { Suspense } from "react";
import { ChatScreen } from "@/components/chat";

export default function HubChatPage() {
  return (
    <Suspense fallback={null}>
      <ChatScreen />
    </Suspense>
  );
}
