/**
 * What each role may open. This only decides what the app offers: the API
 * checks every request itself.
 */
export type Role = "member" | "manager" | "admin";

export const ROLE_LABELS: Record<Role, string> = {
  member: "Member",
  manager: "Manager",
  admin: "Admin",
};

const RANK: Record<Role, number> = { member: 0, manager: 1, admin: 2 };

/** An unknown role gets the least. */
export function toRole(value: string): Role {
  const role = value.toLowerCase();
  return Object.hasOwn(RANK, role) ? (role as Role) : "member";
}

/** Whether `role` is `least` or higher. */
export function hasRole(role: Role, least: Role): boolean {
  return RANK[role] >= RANK[least];
}
