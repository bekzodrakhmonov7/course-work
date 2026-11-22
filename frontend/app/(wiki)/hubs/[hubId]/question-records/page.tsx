"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { triggerBlobDownload } from "@/components/attachments/download";
import { signedIn } from "@/components/attachments/signed-in";
import { useApi } from "@/components/auth-provider";
import { useActiveHub, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { QuestionEnd, QuestionRecordPublic, QuestionRecordsFormat } from "@/lib/api";
import { howMany } from "@/lib/deleted-pages";
import { canSeeQuestionRecords } from "@/lib/permissions";
import { formatDay } from "@/lib/utils";

const ENDS: Record<QuestionEnd, string> = {
  answered: "Answered",
  unsupported: "Unsupported",
  not_found: "Not found",
  failed: "Failed",
  stopped: "Stopped",
};

const LOCATIONS = { on_premises: "on-premises", cloud: "cloud" } as const;

const ms = (value: number | null) => (value === null ? "—" : `${value} ms`);

/**
 * The hub's question records, for its hub administrators: newest first, 50 a page, filtered by end and by UTC day.
 * Each shows the day it was asked, the question, how it ended and the model, and opens to show the answer, the
 * provider, the times, the tokens and the passages; never who asked, the chat session nor the time of day.
 */
export default function QuestionRecordsPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeQuestionRecords(myRole), `/hubs/${hubId}`);
  const [end, setEnd] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const api = useApi();
  // Every record of the hub still kept, downloaded under the name the server gives the file.
  const exporting = useAsyncAction(
    async (format: QuestionRecordsFormat) => {
      const { blob, filename } = await signedIn(api).questionRecords.export(hubId, format);
      triggerBlobDownload(blob, filename);
    },
    { fallback: "Failed to export the question records" }
  );

  const records = useResource(
    (client) =>
      client.questionRecords.list(hubId, {
        end: (end || undefined) as QuestionEnd | undefined,
        from: from || undefined,
        to: to || undefined,
        page,
      }),
    [hubId, end, from, to, page],
    { fallback: "Failed to load the question records", enabled: allowed }
  );

  if (!allowed) return null;

  /** A filter's setter that also goes back to the first page. */
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value);
    setPage(1);
  };

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Question records" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h1 className="text-2xl font-semibold text-[#0B1C30]">Question records</h1>
              <p className="mt-1 text-[13px] text-[#737686]">
                Every question asked here and what the assistant answered, newest first. Who asked is never shown.
              </p>
            </div>
            <div className="flex gap-2">
              {(["csv", "json"] as const).map((format) => (
                <Button
                  key={format}
                  variant="secondary"
                  disabled={exporting.pending}
                  onClick={() => void exporting.run(format)}
                >
                  {`Export ${format.toUpperCase()}`}
                </Button>
              ))}
            </div>
          </div>
          {exporting.error && <ErrorBanner message={exporting.error} />}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <Select
              label="End"
              options={[{ value: "", label: "All ends" }, ...Object.entries(ENDS).map(([value, label]) => ({ value, label }))]}
              value={end}
              onChange={(e) => filter(setEnd)(e.target.value)}
            />
            <Input label="From" type="date" value={from} onChange={(e) => filter(setFrom)(e.target.value)} />
            <Input label="To" type="date" value={to} onChange={(e) => filter(setTo)(e.target.value)} />
          </div>

          {records.status === "error" ? (
            <ErrorBanner message={records.error.message} />
          ) : records.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : records.data.total === 0 ? (
            <p className="text-[13px] text-[#737686]">No question records.</p>
          ) : (
            <>
              <Table label="Question records">
                <Thead>
                  <Tr>
                    <Th>Day</Th>
                    <Th>Question</Th>
                    <Th>End</Th>
                    <Th>Model</Th>
                  </Tr>
                </Thead>
                <Tbody>
                  {records.data.records.map((record) => (
                    <RecordRows
                      key={record.id}
                      record={record}
                      open={open === record.id}
                      onToggle={() => setOpen(open === record.id ? null : record.id)}
                    />
                  ))}
                </Tbody>
              </Table>
              <div className="flex items-center justify-between">
                <p className="text-[13px] text-[#737686]">
                  {`Page ${records.data.page} of ${records.data.pages}, ${howMany(records.data.total, "record")}`}
                </p>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                    Previous
                  </Button>
                  <Button variant="secondary" disabled={page >= records.data.pages} onClick={() => setPage(page + 1)}>
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </main>
    </>
  );
}

function RecordRows({ record, open, onToggle }: { record: QuestionRecordPublic; open: boolean; onToggle: () => void }) {
  const ended = record.reason ? `${ENDS[record.end]}: ${record.reason}` : ENDS[record.end];
  const detailsId = `record-${record.id}`;
  return (
    <>
      <Tr>
        <Td className="whitespace-nowrap text-[13px] text-[#434655]">
          <time dateTime={record.asked_on}>{formatDay(record.asked_on)}</time>
        </Td>
        <Td className="text-[13px] text-[#0B1C30]">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={onToggle}
            className="whitespace-pre-wrap break-words text-left hover:underline"
          >
            {record.question}
          </button>
        </Td>
        <Td className="text-[13px] text-[#434655]">{ended}</Td>
        <Td className="text-[13px] text-[#434655]">{record.model ?? "—"}</Td>
      </Tr>
      {open && (
        <Tr>
          <Td colSpan={4} className="bg-[#F8F9FF]">
            <section id={detailsId} aria-label={`Record of ${record.question}`} className="space-y-2 text-[13px] text-[#434655]">
              <p className="whitespace-pre-wrap break-words text-sm text-[#0B1C30]">{record.answer}</p>
              <p>
                {`Model: ${record.model ?? "—"}`}
                {record.provider && `, ${record.provider}, ${record.location ? LOCATIONS[record.location] : "—"}`}
                {record.prompt_version !== null && `; prompt version ${record.prompt_version}`}
              </p>
              <p>
                {`Search ${ms(record.search_ms)}, first words ${ms(record.first_words_ms)}, total ${ms(record.total_ms)}`}
              </p>
              <p>{`Tokens: ${record.tokens_in ?? "—"} in, ${record.tokens_out ?? "—"} out`}</p>
              {record.found.length > 0 && (
                <ol aria-label="Passages found" className="space-y-0.5">
                  {record.found.map((passage, i) => (
                    <li key={i}>
                      {`[${i + 1}] ${passage.title ?? "No longer exists"}`}
                      {passage.version_number !== null && `, version ${passage.version_number}`}
                      {passage.passage_id !== null && `; passage ${passage.passage_id}, position ${passage.position}`}
                      {`; distance ${passage.distance ?? "—"}, meaning place ${passage.meaning_place ?? "—"}, word place ${passage.word_place ?? "—"}`}
                      {record.named.includes(i + 1) && " (named)"}
                    </li>
                  ))}
                </ol>
              )}
              {record.invented.length > 0 && <p>{`Invented passage numbers: ${record.invented.join(", ")}`}</p>}
            </section>
          </Td>
        </Tr>
      )}
    </>
  );
}
