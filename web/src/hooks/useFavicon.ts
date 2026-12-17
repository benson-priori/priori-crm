import { useEffect } from "react";

import { useIconUrl } from "@/hooks/useContextImages";

/** The organisation's icon in the browser tab, while one is set. */
export function useFavicon(): void {
  const url = useIconUrl();
  useEffect(() => {
    const link = document.querySelector<HTMLLinkElement>("link[rel='icon']");
    if (!url || !link) return;
    const { href, type } = link;
    link.href = url;
    link.type = "";
    return () => {
      link.href = href;
      link.type = type;
    };
  }, [url]);
}
