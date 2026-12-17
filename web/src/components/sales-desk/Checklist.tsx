import { Hourglass, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { TaskDialog } from "@/components/sales-desk/OnboardingDialogs";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DateText } from "@/components/ui/Figures";
import { Checkbox, Input } from "@/components/ui/Inputs";
import { ActionMenu } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { useConfirm } from "@/providers/feedback-context";
import {
  addTask,
  deleteTask,
  updateTask,
  type Onboarding,
  type OnboardingTask,
} from "@/services/onboarding";

const NEW = "new";

/** The tasks of an onboarding, to tick off. A completed one only shows them. */
export function Checklist({
  onboarding: { id, tasks, status },
  onChanged,
}: {
  onboarding: Onboarding;
  onChanged: (onboarding: Onboarding) => void;
}) {
  const confirm = useConfirm();
  const { busy, act } = useAction();
  const [editing, setEditing] = useState<OnboardingTask>();
  const [label, setLabel] = useState("");
  const locked = status === "done";

  const run = async (key: string, action: () => Promise<Onboarding>) => {
    const saved = await act(key, action, "");
    if (saved) onChanged(saved.answer);
    return saved !== undefined;
  };
  const change = (
    task: OnboardingTask,
    changes: Parameters<typeof updateTask>[2]
  ) => run(task.id, () => updateTask(id, task.id, changes));

  const remove = async (task: OnboardingTask) => {
    const yes = await confirm({
      title: "Delete this task?",
      body: task.label,
      confirmLabel: "Delete",
      danger: true,
    });
    if (yes) await run(task.id, () => deleteTask(id, task.id));
  };

  const add = async () => {
    if (await run(NEW, () => addTask(id, label.trim()))) setLabel("");
  };

  return (
    <>
      <ul className="-my-1 divide-y divide-line">
        {tasks.map((task) => (
          <li key={task.id} className="flex items-start gap-3 py-2.5">
            <div className="min-w-0 grow">
              <Checkbox
                label={task.label}
                checked={task.done}
                disabled={locked || busy === task.id}
                onChange={(event) =>
                  void change(task, { done: event.target.checked })
                }
                hint={
                  (task.note || task.completed_at) && (
                    <>
                      {task.note && (
                        <span className="block break-words whitespace-pre-line">
                          {task.note}
                        </span>
                      )}
                      {task.completed_at && (
                        <>
                          Done <DateText value={task.completed_at} />
                        </>
                      )}
                    </>
                  )
                }
              />
            </div>
            {task.waiting && <Badge tone="warn">Waiting on customer</Badge>}
            {!locked && (
              <ActionMenu
                label={`Actions for ${task.label}`}
                items={[
                  !task.done && {
                    label: task.waiting
                      ? "No longer waiting"
                      : "Waiting on the customer",
                    icon: Hourglass,
                    onSelect: () =>
                      void change(task, { waiting: !task.waiting }),
                  },
                  {
                    label: "Edit",
                    icon: Pencil,
                    onSelect: () => setEditing(task),
                  },
                  // There is always something to do, as in the API.
                  tasks.length > 1 && {
                    label: "Delete",
                    icon: Trash2,
                    danger: true,
                    onSelect: () => void remove(task),
                  },
                ]}
              />
            )}
          </li>
        ))}
      </ul>
      {!locked && (
        <form
          className="mt-4 flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (label.trim()) void add();
          }}
        >
          <Input
            aria-label="New task"
            placeholder="Add a task"
            autoComplete="off"
            maxLength={255}
            value={label}
            onChange={(event) => setLabel(event.target.value)}
          />
          <Button
            type="submit"
            icon={Plus}
            disabled={!label.trim()}
            pending={busy === NEW}
          >
            Add
          </Button>
        </form>
      )}
      {editing && (
        <TaskDialog
          onboardingId={id}
          task={editing}
          onClose={() => setEditing(undefined)}
          onSaved={(saved) => {
            setEditing(undefined);
            onChanged(saved);
          }}
        />
      )}
    </>
  );
}
