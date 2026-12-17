import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Input, Textarea } from "@/components/ui/Inputs";
import { ErrorState, FormError, LoadingState } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { errorMessage } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import { useToast } from "@/providers/feedback-context";
import {
  getEmailDraft,
  sendDocument,
  type EmailedAt,
} from "@/services/documents";

const schema = z.object({
  toEmail: z
    .string()
    .trim()
    .pipe(z.email("Enter an email address such as name@example.com.")),
  subject: z
    .string()
    .trim()
    .min(1, "Enter a subject.")
    .max(200, "Use at most 200 characters."),
  body: z
    .string()
    .trim()
    .min(1, "Enter a message.")
    .max(5000, "Use at most 5000 characters."),
  attachPdf: z.boolean(),
});

/** The email of a document, written by the API, to check and change first. */
export function EmailDialog({
  at,
  reference,
  note,
  onClose,
  onSent,
}: {
  at: EmailedAt;
  /** What is emailed, such as "INV-0005" or "Acme's statement". */
  reference: string;
  /** What sending does besides, such as issuing a draft. */
  note?: string | undefined;
  onClose: () => void;
  onSent: () => void;
}) {
  const toast = useToast();
  const draft = useResource(`email-draft/${JSON.stringify(at)}`, (signal) =>
    getEmailDraft(at, signal)
  );
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { toEmail: "", subject: "", body: "", attachPdf: true },
    ...(draft.data && {
      values: {
        toEmail: draft.data.to_email ?? "",
        subject: draft.data.subject,
        body: draft.data.body,
        attachPdf: true,
      },
    }),
  });
  const { errors, isSubmitting } = form.formState;

  const submit = submitWith(
    form,
    async (values) => {
      const { message } = await sendDocument(at, values);
      toast.success(message);
      onSent();
    },
    (field) =>
      ({ to_email: "toEmail", attach_pdf: "attachPdf" })[field] ?? field
  );

  return (
    <Dialog
      title={`Email ${reference}`}
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        draft.data && (
          <DialogActions
            confirmLabel="Send email"
            onCancel={onClose}
            pending={isSubmitting}
          />
        )
      }
    >
      {draft.data ? (
        <>
          {note && <p className="text-sm text-muted">{note}</p>}
          <FormField form={form} name="toEmail" label="To" required>
            {(control) => (
              <Input {...control} type="email" autoComplete="off" />
            )}
          </FormField>
          <FormField form={form} name="subject" label="Subject" required>
            {(control) => <Input {...control} autoComplete="off" />}
          </FormField>
          <FormField form={form} name="body" label="Message" required>
            {(control) => <Textarea {...control} rows={10} />}
          </FormField>
          <Checkbox
            {...form.register("attachPdf")}
            label={`Attach ${draft.data.attachment_name}`}
          />
          <FormError message={errors.root?.message} />
        </>
      ) : draft.error ? (
        <ErrorState
          message={errorMessage(draft.error)}
          onRetry={draft.reload}
        />
      ) : (
        <LoadingState />
      )}
    </Dialog>
  );
}
