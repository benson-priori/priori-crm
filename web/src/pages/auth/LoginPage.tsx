import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { AuthHeading } from "@/components/layout/AuthHeading";
import { Button } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { Checkbox, Input, PasswordInput } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { ApiError } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import { readSignIn, type SignInState } from "@/lib/sign-in";
import { requestCode } from "@/services/auth";

const schema = z.object({
  email: z.email("Enter your email address."),
  password: z.string().min(1, "Enter your password."),
  remember: z.boolean(),
});

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const signIn = readSignIn(location.state, location.search);
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      email: signIn.email,
      password: "",
      remember: signIn.remember,
    },
  });
  const { errors, isSubmitting } = form.formState;

  const submit = submitWith(form, async ({ email, password, remember }) => {
    try {
      await requestCode(email, password);
    } catch (error) {
      // The API uses one message for both steps, and it speaks of a code.
      throw error instanceof ApiError && error.status === 401
        ? new ApiError("That email address or password is not right.", 401)
        : error;
    }
    await navigate("/verify-code", {
      state: { ...signIn, email, remember } satisfies SignInState,
    });
  });

  return (
    <>
      <AuthHeading title="Sign in">
        We will email you a code to finish signing in.
      </AuthHeading>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Email address" error={errors.email?.message}>
          {(control) => (
            <Input
              {...control}
              {...form.register("email")}
              type="email"
              autoComplete="username"
              autoFocus={!signIn.email}
            />
          )}
        </Field>
        <Field
          label="Password"
          error={errors.password?.message}
          aside={
            <Link
              to="/forgot-password"
              state={signIn}
              className="text-sm font-medium text-accent hover:underline"
            >
              Forgotten it?
            </Link>
          }
        >
          {(control) => (
            <PasswordInput
              {...control}
              {...form.register("password")}
              autoComplete="current-password"
              autoFocus={Boolean(signIn.email)}
            />
          )}
        </Field>
        <Checkbox
          {...form.register("remember")}
          label="Keep me signed in"
          hint="Only on a device that is yours."
        />
        <FormError message={errors.root?.message} />
        <Button type="submit" variant="primary" pending={isSubmitting}>
          Continue
        </Button>
      </form>
    </>
  );
}
