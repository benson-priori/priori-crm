/** Every shared component, with made-up content. Only in development. */
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Printer, Trash2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink, IconButton } from "@/components/ui/Button";
import { DataTable, ListTable } from "@/components/ui/DataTable";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field, Fieldset } from "@/components/ui/Field";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import {
  Checkbox,
  Input,
  PasswordInput,
  Radio,
  SearchInput,
  Select,
  Textarea,
} from "@/components/ui/Inputs";
import { ImagePicker } from "@/components/ui/ImagePicker";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { PdfFrame } from "@/components/ui/PdfFrame";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/States";
import { SegmentedControl, Tabs } from "@/components/ui/Tabs";
import { useList } from "@/hooks/useList";
import { useObjectUrl } from "@/hooks/useObjectUrl";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { submitWith } from "@/lib/forms";
import type { Schema } from "@/lib/schema";
import { STATUSES, type StatusKind, type StatusOf } from "@/lib/statuses";
import { useConfirm, useToast } from "@/providers/feedback-context";

interface Row {
  id: string;
  number: string;
  customer: string;
  due: string;
  status: StatusOf<"invoice">;
  amount: string;
  currency: string;
}

const day = (offset: number) =>
  new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);

const ROWS: Row[] = [
  { id: "1", number: "EX-0001", customer: "Example Trading Limited", due: day(12), status: "sent", amount: "1250000.50", currency: "KES" },
  { id: "2", number: "EX-0002", customer: "A Customer With A Rather Long Name Holdings", due: day(-9), status: "overdue", amount: "840.00", currency: "USD" },
  { id: "3", number: "EX-0003", customer: "Sample Stores", due: day(0), status: "partial", amount: "99000", currency: "KES" },
];

// The smallest valid PDF, to see the viewer work under the security policy.
const PDF = `%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 120]/Contents 4 0 R/Resources<</Font<</F1<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>>>>>>>endobj
4 0 obj<</Length 44>>stream
BT /F1 18 Tf 40 60 Td (Example PDF) Tj ET
endstream endobj
trailer<</Root 1 0 R>>`;

export default function GalleryPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "sent" | "overdue">("all");
  const [page, setPage] = useState(1);
  const [dialog, setDialog] = useState(false);
  const [pdf] = useState(() => new Blob([PDF]));
  const rows = ROWS.filter(
    (row) => filter === "all" || row.status === filter
  );

  return (
    <div className="mx-auto flex max-w-340 flex-col gap-5 p-8 max-md:p-3.5">
      <PageHeader
        title="Components"
        description="Everything the screens are built from"
        badge={<StatusBadge kind="invoice" status="partial" />}
        actions={
          <>
            <Button icon={Printer}>Print</Button>
            <Button variant="primary" icon={Plus} onClick={() => setDialog(true)}>
              Open a dialog
            </Button>
          </>
        }
      />
      <Card title="Buttons">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary">Primary</Button>
          <Button>Secondary</Button>
          <Button variant="soft">Soft</Button>
          <Button variant="ghost">Ghost</Button>
          <Button
            variant="danger"
            icon={Trash2}
            onClick={() =>
              void confirm({
                title: "Delete this?",
                body: "It cannot be undone.",
                confirmLabel: "Delete",
                danger: true,
              }).then((yes) => toast.success(yes ? "Deleted." : "Kept."))
            }
          >
            Danger
          </Button>
          <Button pending>Saving</Button>
          <Button disabled>Disabled</Button>
          <Button size="sm">Small</Button>
          <ButtonLink to="/">A link</ButtonLink>
          <IconButton icon={Trash2} label="Delete" />
          <Button onClick={() => toast.error("That did not work.")}>
            Error toast
          </Button>
        </div>
      </Card>
      <Card title="Statuses">
        <div className="flex flex-col gap-2">
          {(Object.keys(STATUSES) as StatusKind[]).map((kind) => (
            <div key={kind} className="flex flex-wrap gap-1.5">
              {Object.keys(STATUSES[kind]).map((status) => (
                <StatusBadge
                  key={status}
                  kind={kind}
                  status={status as StatusOf<typeof kind>}
                />
              ))}
            </div>
          ))}
        </div>
      </Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          label="Status"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "All", count: 3 },
            { value: "sent", label: "Sent", count: 1 },
            { value: "overdue", label: "Overdue", count: 1 },
          ]}
        />
        <SearchInput label="Search invoices" value={search} onChange={setSearch} />
      </div>
      <div>
        <DataTable
          label="Example invoices"
          rows={rows}
          rowKey={(row) => row.id}
          rowLink={(row) => `/dev/components?open=${row.id}`}
          flagged={(row) => row.status === "overdue"}
          columns={[
            { key: "number", header: "Invoice", cell: (row) => row.number },
            { key: "customer", header: "Customer", cell: (row) => row.customer },
            {
              key: "due",
              header: "Due",
              cell: (row) => (
                <span className="flex flex-col max-md:items-end">
                  <DateText value={row.due} />
                  <DueText date={row.due} />
                </span>
              ),
            },
            {
              key: "status",
              header: "Status",
              cell: (row) => <StatusBadge kind="invoice" status={row.status} />,
            },
            {
              key: "amount",
              header: "Amount",
              align: "end",
              cell: (row) => <Money amount={row.amount} currency={row.currency} />,
            },
          ]}
          actions={(row) => (
            <ActionMenu
              label={`Actions for ${row.number}`}
              items={[
                { label: "Print", icon: Printer, onSelect: () => toast.success(`Printed ${row.number}.`) },
                { label: "Open a dialog", onSelect: () => setDialog(true) },
                { label: "Not possible now", disabled: true, onSelect: () => undefined },
                { separator: true },
                { label: "Delete", icon: Trash2, danger: true, onSelect: () => toast.success("Deleted.") },
              ]}
            />
          )}
        />
        <Pagination
          metadata={{ page, per_page: 10, total: 42, total_pages: 5, has_next: page < 5, has_prev: page > 1 }}
          onPage={setPage}
        />
      </div>
      <LiveList />
      <Tabs
        label="Example record"
        tabs={[
          { to: "/dev/components", label: "Overview", end: true },
          { to: "/dev/components/invoices", label: "Invoices", count: 3 },
        ]}
      />
      <ExampleForm />
      <ExampleImage />
      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <LoadingState />
        </Card>
        <Card>
          <EmptyState
            title="No invoices yet"
            message="Invoices you create show here."
            action={<Button variant="primary">New invoice</Button>}
          />
        </Card>
        <Card>
          <ErrorState message="The server had a problem." onRetry={() => undefined} />
        </Card>
      </div>
      <PdfFrame blob={pdf} title="Example PDF" />
      {dialog && (
        <Dialog
          title="Record payment"
          wide
          onClose={() => setDialog(false)}
          onSubmit={(event) => {
            event.preventDefault();
            setDialog(false);
            toast.success("Payment recorded.");
          }}
          footer={
            <DialogActions
              confirmLabel="Record payment"
              onCancel={() => setDialog(false)}
            />
          }
        >
          <Field label="Amount" required>
            {(control) => <Input {...control} type="number" />}
          </Field>
          <ActionMenu label="More" items={[{ label: "One", onSelect: () => undefined }]} />
        </Dialog>
      )}
    </div>
  );
}

/** The real customers of this organisation, the way a list screen is made. */
function LiveList() {
  const list = useList<Schema<"CustomerResponse">>("customers", {
    filters: ["status"],
  });
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2>Customers, from the API</h2>
        <SearchInput
          label="Search customers"
          value={list.search}
          onChange={list.setSearch}
        />
      </div>
      <div>
        <ListTable
          label="Customers"
          list={list}
          empty={{ title: "No customers yet" }}
          rowKey={(row) => row.id}
          columns={[
            { key: "name", header: "Customer", cell: (row) => row.company_name },
            { key: "email", header: "Email", cell: (row) => row.email },
          ]}
        />
        <Pagination metadata={list.metadata} onPage={list.setPage} />
      </div>
    </section>
  );
}

const schema = z.object({
  name: z.string().min(1, "Enter a name."),
  password: z.string(),
  currency: z.string(),
  notes: z.string().max(20, "Use at most 20 characters."),
  active: z.boolean(),
  kind: z.enum(["one", "two"]),
});

function ExampleForm() {
  const toast = useToast();
  const form = useForm<z.input<typeof schema>, unknown, z.output<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      password: "",
      currency: "KES",
      notes: "",
      active: true,
      kind: "one",
    },
  });
  const { errors, isDirty } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const navigate = useNavigate();
  const submit = submitWith(form, async ({ name }) => {
    markSaved();
    toast.success(`Saved ${name}.`);
    await navigate("/");
  });
  return (
    <Card title="Form">
      <form noValidate onSubmit={submit} className="grid gap-4 md:grid-cols-2">
        <Field label="Name" required error={errors.name?.message}>
          {(control) => <Input {...control} {...form.register("name")} />}
        </Field>
        <Field label="Currency">
          {(control) => (
            <Select {...control} {...form.register("currency")}>
              <option>KES</option>
              <option>USD</option>
            </Select>
          )}
        </Field>
        <Field label="Password" hint="Shown with the eye.">
          {(control) => (
            <PasswordInput {...control} {...form.register("password")} />
          )}
        </Field>
        <Field label="Notes" error={errors.notes?.message}>
          {(control) => <Textarea {...control} {...form.register("notes")} />}
        </Field>
        <Fieldset legend="Kind">
          <Radio {...form.register("kind")} value="one" label="One" />
          <Radio {...form.register("kind")} value="two" label="Two" hint="With a hint." />
        </Fieldset>
        <Checkbox {...form.register("active")} label="Active" />
        <Button type="submit" variant="primary" className="justify-self-start">
          Save
        </Button>
      </form>
    </Card>
  );
}

function ExampleImage() {
  const [image, setImage] = useState<Blob>();
  const url = useObjectUrl(image);
  return (
    <Card title="Image" description="Only kept in this page.">
      <ImagePicker
        name="image"
        present={image !== undefined}
        maxKilobytes={300}
        hint="PNG, JPEG or WebP, up to 300 KB"
        preview={
          url ? (
            <img src={url} alt="" className="size-10 rounded-lg object-contain" />
          ) : (
            <span className="text-sm text-muted">No image</span>
          )
        }
        onUpload={(file) => {
          setImage(file);
          return Promise.resolve();
        }}
        onRemove={() => {
          setImage(undefined);
          return Promise.resolve();
        }}
      />
    </Card>
  );
}
