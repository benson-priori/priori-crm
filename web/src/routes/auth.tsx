import type { RouteObject } from "react-router-dom";

import { GuestOnly } from "@/components/guards/GuestOnly";
import { AuthLayout } from "@/components/layout/AuthLayout";
import { page } from "@/routes/lazy";

export const authRoutes: RouteObject = {
  element: <AuthLayout />,
  children: [
    {
      element: <GuestOnly />,
      children: [
        { path: "/login", lazy: page(() => import("@/pages/auth/LoginPage")) },
        {
          path: "/verify-code",
          lazy: page(() => import("@/pages/auth/VerifyCodePage")),
        },
        {
          path: "/choose-organisation",
          lazy: page(() => import("@/pages/auth/ChooseOrganisationPage")),
        },
      ],
    },
    // Open to someone who is signed in too: the link may be for another account.
    {
      path: "/forgot-password",
      lazy: page(() => import("@/pages/auth/ForgotPasswordPage")),
    },
    {
      path: "/reset-password",
      lazy: page(() => import("@/pages/auth/ResetPasswordPage")),
    },
  ],
};
