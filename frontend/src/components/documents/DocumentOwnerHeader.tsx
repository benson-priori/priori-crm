/**
 * DocumentOwnerHeader — the single owner identity block rendered on every
 * document.
 *
 * Display-only: owner details are edited exclusively in Settings
 * (/settings/organisation). On editor surfaces, privileged users get a
 * subtle "Edit in Settings" link instead of inline edit controls.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useCanEditOwner } from "@/hooks/auth-context";
import { useOwnerProfile } from "@/hooks/owner-profile-context";

interface DocumentOwnerHeaderProps {
  /** When true, show the "Edit in Settings" link (editor surfaces only). */
  editable?: boolean;
}

export function DocumentOwnerHeader({
  editable = false,
}: Readonly<DocumentOwnerHeaderProps>) {
  const { profile, logoUrl } = useOwnerProfile();
  // Only privileged users (MANAGER/ADMIN) may edit; the backend 403s everyone
  // else, so never show the Settings link to them
  const canEdit = useCanEditOwner();
  const showEdit = editable && canEdit;
  const [logoError, setLogoError] = useState(false);
  useEffect(() => {
    setLogoError(false);
  }, [logoUrl]);

  const hasLogo = Boolean(logoUrl && !logoError);

  return (
    <div className="flex flex-col gap-6">
      {/* Logo */}
      <div className="flex flex-col items-start gap-3">
        {hasLogo ? (
          <img
            src={logoUrl as string}
            alt=""
            onError={() => setLogoError(true)}
            className="max-h-12 w-auto"
          />
        ) : (
          <div className="h-12 flex items-center text-gray-400 text-sm">
            {profile?.hasLogo ? "" : "No logo"}
          </div>
        )}
      </div>

      {/*
       * Owner identity: the same fields the PDF prints, in the same order.
       * Name, address, then email set off by a gap. Phone, tax PIN and
       * website are deliberately absent here because the document does not
       * carry them either, so what you see on screen is what the customer
       * receives. The tax PIN appears against the VAT line in the totals.
       */}
      <div className="flex flex-col gap-2 text-gray-800">
        <h3 className="font-bold text-sm mb-1">{profile?.fullName ?? ""}</h3>
        {profile?.address && <p className="text-sm">{profile.address}</p>}
        {profile?.locationWatermark && (
          <p className="text-sm">{profile.locationWatermark}</p>
        )}
        {profile?.email && <p className="text-sm mt-2">{profile.email}</p>}
        {showEdit && (
          <Link
            to="/settings/organisation"
            className="text-gray-400 text-xs w-fit mt-1 hover:text-priori-purple hover:underline"
          >
            Edit in Settings
          </Link>
        )}
      </div>
    </div>
  );
}
