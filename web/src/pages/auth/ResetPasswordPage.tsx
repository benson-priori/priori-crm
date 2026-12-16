import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { AuthHeading } from "@/components/layout/AuthHeading";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { PasswordInput } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import { newPassword } from "@/lib/password";
import { linkedOrganisation } from "@/lib/redirects";
import { getSessionState, signOut } from "@/lib/session";
import { useToast } from "@/providers/feedback-context";
import { resetPassword } from "@/services/auth";

const schema = z
  .object({ newPassword, repeat: z.string() })
  .refine((values) => values.newPassword === values.repeat, {
    path: ["repeat"],
    message: "The two passwords are not the same.",
  });

interface LinkState {
  token: string;
  invite: boolean;
  organisation: string | null;
}

/**
 * Choosing a password, from a "forgotten password" email or an invitation.
 * Both are the same link; an invitation adds `invite=1`.
 */
export default function ResetPasswordPage() {
  const { search, state } = useLocation();
  const params = new URLSearchParams(search);
  const token = params.get("token");
  if (token) {
    // Out of the address at once, so it is not copied, bookmarked or seen.
    const link: LinkState = {
      token,
      invite: params.get("invite") === "1",
      organisation: linkedOrganisation(search),
    };
    return <Navigate to="/reset-password" replace state={link} />;
  }
  const link = state as Partial<LinkState> | null;
  if (typeof link?.token !== "string" || !link.token) return <NoLink />;
  return (
    <ChoosePassword
      token={link.token}
      invite={link.invite === true}
      organisation={link.organisation ?? null}
    />
  );
}

function NoLink() {
  return (
    <div className="flex flex-col gap-2">
      <AuthHeading title="This link is not complete">
        Open the link in the email again, or ask for a new one.
      </AuthHeading>
      <ButtonLink to="/forgot-password" variant="primary">
        Ask for a new link
      </ButtonLink>
      <ButtonLink to="/login" variant="ghost">
        Back to sign in
      </ButtonLink>
    </div>
  );
}

function ChoosePassword({ token, invite, organisation }: LinkState) {
  const navigate = useNavigate();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { newPassword: "", repeat: "" },
  });
  const { errors, isSubmitting } = form.formState;

  const submit = submitWith(form, async (values) => {
    await resetPassword(token, values.newPassword);
    // Whoever was signed in here, this account is the one to go on with.
    if (getSessionState().status === "signed-in") signOut();
    toast.success("Your password is saved. Sign in with it now.");
    const query = organisation ? `?org=${encodeURIComponent(organisation)}` : "";
    await navigate(`/login${query}`, { replace: true });
  });

  return (
    <>
      <AuthHeading
        title={invite ? "Welcome to Business Central" : "Choose a new password"}
      >
        {invite
          ? "Choose a password to accept your invitation."
          : "You will be signed out everywhere else."}
      </AuthHeading>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <Field
          label="New password"
          hint="At least 8 characters, with a letter and a number."
          error={errors.newPassword?.message}
        >
          {(control) => (
            <PasswordInput
              {...control}
              {...form.register("newPassword")}
              autoComplete="new-password"
              autoFocus
            />
          )}
        </Field>
        <Field label="Repeat the password" error={errors.repeat?.message}>
          {(control) => (
            <PasswordInput
              {...control}
              {...form.register("repeat")}
              autoComplete="new-password"
            />
          )}
        </Field>
        <FormError message={errors.root?.message} />
        <Button type="submit" variant="primary" pending={isSubmitting}>
          {invite ? "Accept the invitation" : "Save the password"}
        </Button>
        {errors.root && (
          <ButtonLink to="/forgot-password" variant="ghost">
            Ask for a new link
          </ButtonLink>
        )}
      </form>
    </>
  );
}
