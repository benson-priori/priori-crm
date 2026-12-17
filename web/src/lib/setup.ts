/** Settings that must be in place before anything else is loaded. */
import { z } from "zod";

// zod would compile its checks with `new Function`, which our content
// security policy blocks.
z.config({ jitless: true });
