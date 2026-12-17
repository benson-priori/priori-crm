import { KeyRound } from "lucide-react";
import { useState } from "react";

import { Avatar } from "@/components/ui/Avatar";
import { Button } from "@/components/ui/Button";
import { ImagePicker } from "@/components/ui/ImagePicker";
import { Card } from "@/components/ui/Page";
import { useAvatarUrl } from "@/hooks/useContextImages";
import { errorMessage, isCancelled } from "@/lib/errors";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { requestPasswordReset } from "@/services/auth";
import { removeAvatar, uploadAvatar } from "@/services/me";

/** The person's picture and password. Each is done on its own, at once. */
export function AccountCard() {
  const { context, reload } = useOrganisation();
  const { email, firstName, lastName, hasAvatar } = context.user;
  const url = useAvatarUrl();
  const toast = useToast();
  const [sending, setSending] = useState(false);
  const then = (action: Promise<unknown>) => action.then(reload);

  const sendLink = async () => {
    setSending(true);
    try {
      await requestPasswordReset(email);
      toast.success(`A link to choose a new password is on its way to ${email}.`);
    } catch (error) {
      if (!isCancelled(error)) toast.error(errorMessage(error));
    } finally {
      setSending(false);
    }
  };

  return (
    <Card title="Your account" description={`You sign in with ${email}.`}>
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4">
        <ImagePicker
          name="picture"
          present={hasAvatar ?? false}
          maxKilobytes={10 * 1024}
          hint="PNG, JPEG or WebP, up to 10 MB"
          preview={<Avatar name={`${firstName} ${lastName}`} src={url} />}
          onUpload={(file) => then(uploadAvatar(file))}
          onRemove={() => then(removeAvatar())}
        />
        <div className="flex flex-col gap-1.5">
          <div>
            <Button
              size="sm"
              icon={KeyRound}
              pending={sending}
              onClick={() => void sendLink()}
            >
              Change password
            </Button>
          </div>
          <p className="text-xs text-muted">
            We email you a link. Using it signs you out everywhere.
          </p>
        </div>
      </div>
    </Card>
  );
}
