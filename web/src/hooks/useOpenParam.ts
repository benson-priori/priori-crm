import { useSearchParams } from "react-router-dom";

/**
 * A dialog or panel that is open in the address, such as `?product=…`. It can
 * be linked to, and Back closes it. The filters of the page stay as they are.
 */
export function useOpenParam(name: string) {
  const [params, setParams] = useSearchParams();
  const changed = (value: string | undefined) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    return next;
  };
  return {
    value: params.get(name) ?? undefined,
    /** The address of this page with it open. */
    address: (value: string) => `?${changed(value)}`,
    open: (value: string) => setParams(changed(value)),
    close: () => setParams(changed(undefined), { replace: true }),
  };
}

/** Whether the form to add something is open. The menus link to it. */
export const ADD = "add";
