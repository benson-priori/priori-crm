import { Outlet } from "react-router-dom";

/** Around signing in and everything before it. */
export function AuthLayout() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-6 bg-linear-to-b from-plum-800 to-plum-900 px-4 py-8">
      <div className="flex items-center gap-3 text-white">
        <img src="/logo.svg" alt="" className="size-9 rounded-button bg-white p-1" />
        <span className="font-heading text-lg font-semibold">
          Business Central
        </span>
      </div>
      <main className="w-full max-w-105 rounded-modal bg-surface p-7 shadow-float max-sm:p-5">
        <Outlet />
      </main>
    </div>
  );
}
