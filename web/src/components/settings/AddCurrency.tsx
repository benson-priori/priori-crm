import { Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { Options, Select } from "@/components/ui/Inputs";
import { CURRENCY_CODES, currencyName } from "@/lib/currencies";

export function AddCurrency({
  used,
  onAdd,
}: {
  used: readonly string[];
  onAdd: (code: string) => void;
}) {
  const [code, setCode] = useState("");
  const options = CURRENCY_CODES.filter((item) => !used.includes(item)).map(
    (item) => ({ value: item, label: `${item}, ${currencyName(item)}` })
  );
  return (
    <div className="mt-3 flex flex-wrap items-end gap-2 border-t border-line pt-4">
      <Field label="Add a currency" className="w-65 max-sm:w-full">
        {(control) => (
          <Select
            {...control}
            value={code}
            onChange={(event) => setCode(event.target.value)}
          >
            <option value="">Choose a currency</option>
            <Options options={options} />
          </Select>
        )}
      </Field>
      <Button
        icon={Plus}
        disabled={!code}
        onClick={() => {
          onAdd(code);
          setCode("");
        }}
      >
        Add
      </Button>
    </div>
  );
}
