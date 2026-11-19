"use client";

import { useParams } from "next/navigation";
import { useActiveHub, useRequireAccess, WikiTopbar } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import { useResource } from "@/components/ui/use-resource";
import { canManageHub } from "@/lib/permissions";
import { parseApiDate } from "@/lib/utils";

/**
 * The hub's questions that ended "not found", for its hub administrators: the text, the reason and the time, newest
 * first, never who asked. Read only, archived hub or not.
 */
export default function NotFoundQuestionsPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canManageHub(myRole), `/hubs/${hubId}`);
  const questions = useResource((client) => client.notFoundQuestions.list(hubId), [hubId], {
    fallback: "Failed to load the questions",
    enabled: allowed,
  });

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Not found questions" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Not found questions</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Questions asked here that the hub&apos;s content did not answer. Unrelated: nothing found relates to the
              question. Unanswered: what was found relates to it but does not answer it.
            </p>
          </div>
          {questions.status === "error" ? (
            <ErrorBanner message={questions.error.message} />
          ) : questions.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : questions.data.length === 0 ? (
            <p className="text-[13px] text-[#737686]">No question asked here has ended “not found”.</p>
          ) : (
            <ul
              aria-label="Not found questions"
              className="divide-y divide-[#C3C6D7] rounded-lg border border-[#C3C6D7] bg-white"
            >
              {questions.data.map((q, i) => (
                <li key={i} className="px-5 py-3">
                  <p className="whitespace-pre-wrap break-words text-sm text-[#0B1C30]">{q.question}</p>
                  <p className="text-[12px] text-[#737686]">
                    <span className="rounded-full bg-[#EAEDFF] px-2 py-0.5 font-medium text-[#434655]">{q.reason}</span>{" "}
                    <time dateTime={q.asked_at}>{parseApiDate(q.asked_at).toLocaleString()}</time>
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>
    </>
  );
}
