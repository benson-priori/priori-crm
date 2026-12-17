import { LogOut } from "lucide-react";
import { Suspense } from "react";
import { Outlet } from "react-router-dom";

import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/States";
import { Tabs } from "@/components/ui/Tabs";
import { OPERATOR, OPERATOR_HISTORY } from "@/lib/platform";
import { signOut } from "@/lib/session";

/** Around the operator's pages. Without a menu: there is no organisation here. */
export default function OperatorShell() {
  return (
    <>
      <a
        href="#main"
        className="fixed start-3 top-3 z-50 -translate-y-20 rounded-button bg-surface px-3 py-2 text-sm font-medium text-accent shadow-float focus:translate-y-0"
      >
        Skip to content
      </a>
      <header className="bg-linear-to-r from-plum-800 to-plum-900 text-white">
        <div className="mx-auto flex min-h-14.5 max-w-300 items-center gap-3 px-8 py-2.5 max-lg:px-4">
          <img
            src="/logo.svg"
            alt=""
            className="size-8 rounded-button bg-white p-1"
          />
          <p className="min-w-0 flex-1 font-heading font-semibold">
            Business Central
            <span className="block text-xs font-normal text-plum-text">
              Platform operator
            </span>
          </p>
          <Button size="sm" icon={LogOut} onClick={signOut}>
            Sign out
          </Button>
        </div>
      </header>
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto w-full max-w-300 px-8 pt-3 pb-12 outline-none max-lg:px-4"
      >
        <div className="mb-5">
          <Tabs
            label="Platform"
            tabs={[
              { to: OPERATOR, label: "Organisations", end: true },
              { to: OPERATOR_HISTORY, label: "History" },
            ]}
          />
        </div>
        <Suspense fallback={<LoadingState />}>
          <Outlet />
        </Suspense>
      </main>
    </>
  );
}
