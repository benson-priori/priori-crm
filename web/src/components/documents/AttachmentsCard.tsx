import { Download, Paperclip, Trash2 } from "lucide-react";
import { useRef } from "react";

import { Button, IconButton } from "@/components/ui/Button";
import { DateText } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { useAction } from "@/hooks/useAction";
import {
  ATTACHMENT_TYPES,
  attachmentProblem,
  fileSize,
} from "@/lib/attachments";
import { useConfirm, useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  attachFile,
  deleteAttachment,
  downloadAttachment,
  type AttachedTo,
  type Attachment,
} from "@/services/attachments";

/** The files of an order or an expense. Everyone adds, managers remove. */
export function AttachmentsCard({
  to,
  files,
  maxMegabytes,
  onChanged,
}: {
  to: AttachedTo;
  files: readonly Attachment[];
  maxMegabytes: number;
  onChanged: () => void;
}) {
  const { can } = useOrganisation();
  const toast = useToast();
  const confirm = useConfirm();
  const { busy, act } = useAction();
  const input = useRef<HTMLInputElement>(null);

  const attach = async (file: File) => {
    const problem = attachmentProblem(file, maxMegabytes);
    if (problem) return toast.error(problem);
    const done = await act(
      "attach",
      () => attachFile(to, file, "view"),
      `${file.name} is attached.`
    );
    if (done) onChanged();
  };
  const remove = async ({ id, filename }: Attachment) => {
    const yes = await confirm({
      title: `Remove ${filename}?`,
      body: "The file is deleted for everyone. You cannot undo this.",
      confirmLabel: "Remove",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      id,
      () => deleteAttachment(to, id),
      `${filename} is removed.`
    );
    if (done) onChanged();
  };

  return (
    <Card
      title="Attachments"
      actions={
        <Button
          size="sm"
          variant="ghost"
          icon={Paperclip}
          pending={busy === "attach"}
          onClick={() => input.current?.click()}
        >
          Attach
        </Button>
      }
    >
      <input
        ref={input}
        type="file"
        accept={ATTACHMENT_TYPES}
        hidden
        aria-label="Choose a file to attach"
        onChange={(event) => {
          const file = event.target.files?.[0];
          // The same file can be chosen again after a problem.
          event.target.value = "";
          if (file) void attach(file);
        }}
      />
      {files.length === 0 ? (
        <p className="text-sm text-muted">
          None yet. A PDF, image, Word, Excel, text or CSV file of {maxMegabytes}{" "}
          MB at most.
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-line text-sm">
          {files.map((file) => (
            <li
              key={file.id}
              className="flex items-center justify-between gap-2 py-2 first:pt-0 last:pb-0"
            >
              <div className="min-w-0">
                <p className="break-all text-head">{file.filename}</p>
                <p className="text-xs text-muted">
                  {fileSize(file.file_size_bytes)} ·{" "}
                  <DateText value={file.uploaded_at} />
                </p>
              </div>
              <div className="flex shrink-0 gap-1">
                <IconButton
                  size="sm"
                  icon={Download}
                  label={`Download ${file.filename}`}
                  disabled={Boolean(busy)}
                  onClick={() =>
                    void act(file.id, () => downloadAttachment(to, file), "")
                  }
                />
                {can({ role: "manager" }) && (
                  <IconButton
                    size="sm"
                    icon={Trash2}
                    label={`Remove ${file.filename}`}
                    disabled={Boolean(busy)}
                    onClick={() => void remove(file)}
                  />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
