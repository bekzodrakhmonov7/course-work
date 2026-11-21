"use client";

import { useParams } from "next/navigation";
import { useActiveHub, useRequireAccess, WikiTopbar } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import { canSeeGapReport } from "@/lib/permissions";
import { formatDay } from "@/lib/utils";

/**
 * The hub's gap report, for its editors and hub administrators: one line per question that ended "not found", as last
 * asked, with how many times it was asked, the reason and the day; never who asked nor the time of day. Read only,
 * archived hub or not.
 */
export default function GapReportPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeGapReport(myRole), `/hubs/${hubId}`);
  const gaps = useResource((client) => client.gapReport.read(hubId), [hubId], {
    fallback: "Failed to load the gap report",
    enabled: allowed,
  });

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Gap report" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Gap report</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Questions asked here that the hub&apos;s content did not answer, the most asked first. Unrelated: nothing
              found relates to the question. Unanswered: what was found relates to it but does not answer it.
            </p>
          </div>
          {gaps.status === "error" ? (
            <ErrorBanner message={gaps.error.message} />
          ) : gaps.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : gaps.data.length === 0 ? (
            <p className="text-[13px] text-[#737686]">No question asked here has ended “not found”.</p>
          ) : (
            <ul aria-label="Gap report" className="divide-y divide-[#C3C6D7] rounded-lg border border-[#C3C6D7] bg-white">
              {gaps.data.map((gap, i) => (
                <li key={i} className="px-5 py-3">
                  <p className="whitespace-pre-wrap break-words text-sm text-[#0B1C30]">{gap.question}</p>
                  <p className="text-[12px] text-[#737686]">
                    <span>{`Asked ${howMany(gap.times_asked, "time")}`}</span>{" "}
                    <span className="rounded-full bg-[#EAEDFF] px-2 py-0.5 font-medium text-[#434655]">{gap.reason}</span>{" "}
                    <time dateTime={gap.last_asked_on}>{formatDay(gap.last_asked_on)}</time>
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
