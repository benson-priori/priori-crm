import { SegmentedControl } from "@/components/ui/Tabs";
import { useOrganisation } from "@/providers/organisation-context";

/** The one currency a report is in. Hidden when there is only one. */
export function CurrencySwitch({
  value,
  onChange,
}: {
  value: string;
  onChange: (currency: string) => void;
}) {
  const { context } = useOrganisation();
  if (context.allCurrencies.length < 2) return null;
  return (
    <SegmentedControl
      label="Currency"
      value={value}
      onChange={onChange}
      options={context.allCurrencies.map((code) => ({
        value: code,
        label: code,
      }))}
    />
  );
}
