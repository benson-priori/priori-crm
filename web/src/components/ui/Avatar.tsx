import { cn } from "@/lib/cn";
import { initials } from "@/lib/formats";

/** Initials, or an image when there is one. Decoration: the name is beside it. */
export function Avatar({
  name,
  src,
  square = false,
}: {
  name: string;
  src?: string | undefined;
  /** Organisations and companies are square, people round. */
  square?: boolean;
}) {
  const shape = cn(
    "size-8.5 shrink-0",
    square ? "rounded-[10px]" : "rounded-full"
  );
  if (src) {
    return <img src={src} alt="" className={cn(shape, "bg-white object-contain")} />;
  }
  return (
    <span
      aria-hidden
      className={cn(
        shape,
        "grid place-items-center bg-linear-135 from-accent to-accent-hover font-heading text-xs font-semibold text-white"
      )}
    >
      {initials(name)}
    </span>
  );
}
