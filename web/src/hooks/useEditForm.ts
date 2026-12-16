import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, type SubmitEventHandler } from "react";
import {
  useForm,
  type DefaultValues,
  type FieldValues,
  type UseFormReturn,
} from "react-hook-form";
import type { ZodType } from "zod";

import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { submitWith } from "@/lib/forms";
import { useToast } from "@/providers/feedback-context";

export interface EditForm<Input extends FieldValues, Output = Input> {
  form: UseFormReturn<Input, unknown, Output>;
  submit: SubmitEventHandler<HTMLFormElement>;
  /** Put everything back to what is saved. */
  discard: () => void;
}

/**
 * A form that stays on its page and edits something already loaded: it opens
 * with `saved`, warns before changes are lost, and shows what the save
 * returned. While nothing is changed it follows newer data.
 *
 * `save` gets what was saved when the form opened, to send only what differs.
 */
export function useEditForm<Saved, Input extends FieldValues, Output>({
  saved,
  toForm,
  schema,
  save,
  rename,
  message = "Your changes are saved.",
}: {
  saved: Saved;
  toForm: (saved: Saved) => Input;
  schema: ZodType<Output, Input>;
  save: (values: Output, opened: Saved) => Promise<Saved>;
  rename?: (field: string) => string;
  message?: string;
}): EditForm<Input, Output> {
  const toast = useToast();
  const form = useForm<Input, unknown, Output>({
    resolver: zodResolver(schema),
    defaultValues: toForm(saved) as DefaultValues<Input>,
  });
  const { isDirty } = form.formState;
  useUnsavedChanges(isDirty);

  const opened = useRef(saved);
  const toFormRef = useRef(toForm);
  useEffect(() => {
    toFormRef.current = toForm;
  });
  const { reset } = form;
  useEffect(() => {
    if (isDirty || opened.current === saved) return;
    opened.current = saved;
    reset(toFormRef.current(saved));
  }, [saved, isDirty, reset]);

  return {
    form,
    submit: (event) =>
      void submitWith(
        form,
        async (values) => {
          const next = await save(values, opened.current);
          opened.current = next;
          reset(toForm(next));
          toast.success(message);
        },
        rename
      )(event),
    discard: () => reset(toForm(opened.current)),
  };
}
