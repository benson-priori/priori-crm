import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useLocation } from "react-router-dom";
import { z } from "zod";

import { AuthHeading } from "@/components/layout/AuthHeading";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import { readSignIn } from "@/lib/sign-in";
import { requestPasswordReset } from "@/services/auth";

const schema = z.object({ email: z.email("Enter your email address.") });

export default function ForgotPasswordPage() {
  const signIn = readSignIn(useLocation().state);
  const [sentTo, setSentTo] = useState<string>();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: signIn.email },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(form, async ({ email }) => {
    await requestPasswordReset(email);
    setSentTo(email);
  });

  const back = (
    <ButtonLink to="/login" state={signIn} variant="ghost">
      Back to sign in
    </ButtonLink>
  );

  if (sentTo) {
    return (
      <div role="status" className="flex flex-col">
        <AuthHeading title="Check your email">
          {/* The same words whether or not there is an account. */}
          If <span className="font-medium break-all text-head">{sentTo}</span>{" "}
          has an account, a link to choose a new password is on its way. Look in
          your spam folder too.
        </AuthHeading>
        {back}
      </div>
    );
  }
  return (
    <>
      <AuthHeading title="Forgotten your password?">
        We will email you a link to choose a new one.
      </AuthHeading>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Email address" error={errors.email?.message}>
          {(control) => (
            <Input
              {...control}
              {...form.register("email")}
              type="email"
              autoComplete="username"
              autoFocus
            />
          )}
        </Field>
        <FormError message={errors.root?.message} />
        <Button type="submit" variant="primary" pending={isSubmitting}>
          Send the link
        </Button>
        {back}
      </form>
    </>
  );
}
