import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { AuthHeading } from "@/components/layout/AuthHeading";
import { Button } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { CodeInput } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { errorMessage } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import { readSignIn, type SignInState } from "@/lib/sign-in";
import { useAuth } from "@/providers/auth-context";
import { useToast } from "@/providers/feedback-context";
import { resendCode, verifyCode } from "@/services/auth";

const LENGTH = 6;
/** As long as a code works. Until then the API sends no other, without saying so. */
const RESEND_AFTER_S = 5 * 60;

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

const schema = z.object({
  code: z.string().regex(/^\d{6}$/, "Enter the six digits from the email."),
});

export default function VerifyCodePage() {
  const signIn = readSignIn(useLocation().state);
  if (!signIn.email) return <Navigate to="/login" replace state={signIn} />;
  return <VerifyCode signIn={signIn} />;
}

function VerifyCode({ signIn }: { signIn: SignInState }) {
  const { email, remember, organisation } = signIn;
  const { setChoice } = useAuth();
  const navigate = useNavigate();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { code: "" },
  });
  const { errors, isSubmitting } = form.formState;

  const submit = submitWith(form, async ({ code }) => {
    try {
      const result = await verifyCode({ email, code, remember, organisation });
      // With a token this browser is signed in, and GuestOnly moves on.
      if (!result.choice_token) return;
      setChoice({
        choiceToken: result.choice_token,
        organisations: result.organisations ?? [],
        remember,
      });
      await navigate("/choose-organisation", { replace: true, state: signIn });
    } catch (error) {
      form.resetField("code");
      form.setFocus("code");
      throw error;
    }
  });

  const code = form.register("code", {
    setValueAs: (value: string) => value.trim(),
  });
  return (
    <>
      <AuthHeading title="Check your email">
        We sent a six-digit code to{" "}
        <span className="font-medium break-all text-head">{email}</span>.
      </AuthHeading>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Code" error={errors.code?.message}>
          {(control) => (
            <CodeInput
              {...control}
              {...code}
              autoFocus
              readOnly={isSubmitting}
              onChange={(event) => {
                const digits = event.target.value.replace(/\D/g, "");
                event.target.value = digits;
                void code.onChange(event);
                if (digits.length === LENGTH && !isSubmitting) void submit();
              }}
            />
          )}
        </Field>
        <FormError message={errors.root?.message} />
        <Button type="submit" variant="primary" pending={isSubmitting}>
          Sign in
        </Button>
      </form>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        <Link
          to="/login"
          state={signIn}
          className="text-sm font-medium text-accent hover:underline"
        >
          Use another account
        </Link>
        <Resend email={email} />
      </div>
    </>
  );
}

function Resend({ email }: { email: string }) {
  const toast = useToast();
  const [left, setLeft] = useState(RESEND_AFTER_S);
  const [sending, setSending] = useState(false);
  useEffect(() => {
    if (left === 0) return;
    const timer = setTimeout(() => setLeft(left - 1), 1000);
    return () => clearTimeout(timer);
  }, [left]);

  const resend = async () => {
    setSending(true);
    try {
      await resendCode(email);
      setLeft(RESEND_AFTER_S);
      toast.success("We sent a new code.");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSending(false);
    }
  };
  return (
    <Button
      size="sm"
      variant="ghost"
      disabled={left > 0}
      pending={sending}
      onClick={() => void resend()}
    >
      {left > 0 ? `New code in ${clock(left)}` : "Send a new code"}
    </Button>
  );
}
