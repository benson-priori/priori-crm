/** The people of this organisation, their roles and their invitations. */
import { apiGet, apiSend } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Member = Schema<"Member">;

const PATH = "organisation/members";

export const getMembers = async (signal?: AbortSignal): Promise<Member[]> =>
  (await apiGet<Schema<"MembersResponse">>(PATH, undefined, signal)).members;

export const inviteMember = (invitation: Schema<"MemberInvite">) =>
  apiSend<Member>("POST", PATH, invitation);

export const updateMember = (id: string, changes: Schema<"MemberUpdate">) =>
  apiSend<Member>("PATCH", `${PATH}/${id}`, changes);

export const resendInvitation = (id: string) =>
  apiSend<Member>("POST", `${PATH}/${id}/resend-invitation`);

export const removeMember = (id: string) =>
  apiSend<undefined>("DELETE", `${PATH}/${id}`);
