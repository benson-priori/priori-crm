import { z } from "zod";

/** Mirrors the API: 2 to 40 lower-case letters, digits and hyphens. */
export const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$/;

const slugField = z
  .string()
  .trim()
  .toLowerCase()
  .regex(
    SLUG_PATTERN,
    "Use 2 to 40 lower-case letters, digits and hyphens, starting and ending with a letter or digit"
  );

const nameField = z
  .string()
  .trim()
  .min(1, "Enter a name")
  .max(255, "Name must be at most 255 characters");

export const organisationCreateSchema = z.object({
  name: nameField,
  slug: slugField,
  adminEmail: z.email("Please enter a valid email address").max(255),
  adminFirstName: z.string().trim().min(1, "Enter a first name").max(100),
  adminLastName: z.string().trim().min(1, "Enter a last name").max(100),
});

export const organisationEditSchema = z.object({
  name: nameField,
  slug: slugField,
});

export type OrganisationCreateData = z.infer<typeof organisationCreateSchema>;
export type OrganisationEditData = z.infer<typeof organisationEditSchema>;
