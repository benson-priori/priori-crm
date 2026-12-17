import { Paperclip, X } from "lucide-react";
import { useId, useRef, useState } from "react";

import { Button, IconButton } from "@/components/ui/Button";
import {
  ATTACHMENT_TYPES,
  attachmentProblem,
  fileSize,
} from "@/lib/attachments";

/** Files to attach once the expense they belong to is saved. */
export function FilesField({
  files,
  maxMegabytes,
  onChange,
}: {
  files: readonly File[];
  maxMegabytes: number;
  onChange: (files: readonly File[]) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string>();

  const add = (chosen: readonly File[]) => {
    const problems = chosen.map((file) => attachmentProblem(file, maxMegabytes));
    setProblem(problems.filter(Boolean).join(" ") || undefined);
    onChange([...files, ...chosen.filter((_, place) => !problems[place])]);
  };

  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-1.5">
      <p id={id} className="text-sm font-medium text-head">
        Attachments
      </p>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept={ATTACHMENT_TYPES}
        aria-label="Choose files to attach"
        onChange={(event) => {
          const chosen = [...(event.target.files ?? [])];
          // The same file can be chosen again after it was taken off.
          event.target.value = "";
          add(chosen);
        }}
      />
      {files.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
          {files.map((file, place) => (
            <li
              key={`${file.name}/${place}`}
              className="flex items-center justify-between gap-2 rounded-button bg-neutral-bg py-1 ps-3 pe-1"
            >
              <span className="min-w-0 break-all text-head">
                {file.name}{" "}
                <span className="text-xs text-muted">
                  {fileSize(file.size)}
                </span>
              </span>
              <IconButton
                size="sm"
                icon={X}
                label={`Take off ${file.name}`}
                onClick={() => onChange(files.filter((_, at) => at !== place))}
              />
            </li>
          ))}
        </ul>
      )}
      <div>
        <Button
          size="sm"
          icon={Paperclip}
          onClick={() => input.current?.click()}
        >
          Choose files
        </Button>
      </div>
      <p className="text-xs text-muted">
        The bill or the receipt. {maxMegabytes} MB at most for each.
      </p>
      {problem && (
        <p role="alert" className="text-xs text-bad">
          {problem}
        </p>
      )}
    </div>
  );
}
