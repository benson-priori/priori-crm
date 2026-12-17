import { isHexColour } from "@/lib/colours";

/**
 * Roughly how a document looks with these colours and this name. There are
 * no figures in it: grey bars stand for the content.
 */
export function BrandPreview({
  name,
  tagline,
  logoUrl,
  primary,
  accent,
}: {
  name: string;
  tagline: string;
  logoUrl: string | undefined;
  primary: string;
  accent: string;
}) {
  // While a colour is being typed it is not one yet.
  const header = isHexColour(primary) ? primary : "#cfcada";
  const mark = isHexColour(accent) ? accent : "#cfcada";
  const band = `linear-gradient(90deg, ${header}, ${mark})`;
  return (
    <div
      role="img"
      aria-label="Example of a document with these colours"
      className="flex flex-col overflow-hidden rounded-lg bg-white pb-4 text-head ring-1 ring-line-2"
    >
      <div className="h-1" style={{ background: band }} />
      <div className="flex items-start justify-between gap-3 p-4">
        <div className="min-w-0">
          {logoUrl ? (
            <img src={logoUrl} alt="" className="h-7 max-w-30 object-contain object-left" />
          ) : (
            <span
              className="grid size-7 place-items-center rounded-md font-heading text-sm font-semibold text-white"
              style={{ background: header }}
            >
              {name.trim().charAt(0).toUpperCase()}
            </span>
          )}
          <p className="mt-1 truncate font-heading text-xs font-semibold">{name}</p>
          {tagline && <p className="truncate text-2xs text-muted">{tagline}</p>}
        </div>
        <span className="text-xs tracking-widest">INVOICE</span>
      </div>
      <div
        className="mx-4 flex items-center justify-between rounded-md px-3 py-3.5"
        style={{ background: band }}
      >
        <Bar className="w-20 bg-white/70" />
        <Bar className="w-14 bg-white/70" />
      </div>
      <div className="mx-4 mt-3 flex flex-col gap-2">
        <div className="h-4 rounded-sm bg-neutral-bg" />
        <Bar className="w-full bg-line-2" />
        <Bar className="w-4/5 bg-line-2" />
        <div
          className="flex w-1/2 items-center justify-between self-end rounded-sm px-2 py-1 text-2xs text-white"
          style={{ background: header }}
        >
          Total
          <Bar className="w-10 bg-white/70" />
        </div>
      </div>
    </div>
  );
}

const Bar = ({ className }: { className: string }) => (
  <span className={`block h-2 rounded-full ${className}`} />
);
