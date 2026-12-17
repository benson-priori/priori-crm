import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useFieldArray, type UseFormReturn } from "react-hook-form";

import { Button, IconButton } from "@/components/ui/Button";
import { Input } from "@/components/ui/Inputs";
import type { SalesDeskInput } from "@/lib/settings/schemas";

const MOST = 20;

/** The tasks of a new onboarding, in order. */
export function TaskList<Output>({
  form,
  canEdit,
}: {
  form: UseFormReturn<SalesDeskInput, unknown, Output>;
  canEdit: boolean;
}) {
  const { fields, append, move, remove } = useFieldArray({
    control: form.control,
    name: "onboardingTasks",
  });
  const errors = form.formState.errors.onboardingTasks;

  return (
    <div className="flex flex-col gap-3">
      <ol className="flex flex-col gap-2">
        {fields.map((field, index) => {
          const problem = errors?.[index]?.label?.message;
          const task = `task ${index + 1}`;
          return (
            <li key={field.id} className="flex flex-col gap-1">
              <div className="flex items-center gap-1.5">
                <span aria-hidden className="figures w-5 text-end text-sm text-muted">
                  {index + 1}.
                </span>
                <Input
                  {...form.register(`onboardingTasks.${index}.label`)}
                  aria-label={`Task ${index + 1}`}
                  aria-invalid={problem ? true : undefined}
                  aria-describedby={problem ? `${field.id}-error` : undefined}
                />
                {canEdit && (
                  <span className="flex shrink-0">
                    <IconButton
                      size="sm"
                      icon={ArrowUp}
                      label={`Move ${task} up`}
                      disabled={index === 0}
                      onClick={() => move(index, index - 1)}
                    />
                    <IconButton
                      size="sm"
                      icon={ArrowDown}
                      label={`Move ${task} down`}
                      disabled={index === fields.length - 1}
                      onClick={() => move(index, index + 1)}
                    />
                    <IconButton
                      size="sm"
                      icon={Trash2}
                      label={`Remove ${task}`}
                      disabled={fields.length === 1}
                      onClick={() => remove(index)}
                    />
                  </span>
                )}
              </div>
              {problem && (
                <p id={`${field.id}-error`} role="alert" className="ms-6.5 text-xs text-bad">
                  {problem}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      {errors?.message && (
        <p role="alert" className="text-xs text-bad">
          {errors.message}
        </p>
      )}
      {canEdit && fields.length < MOST && (
        <div>
          <Button size="sm" icon={Plus} onClick={() => append({ label: "" })}>
            Add a task
          </Button>
        </div>
      )}
    </div>
  );
}
