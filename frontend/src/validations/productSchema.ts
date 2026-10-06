import { z } from "zod";

// Shape checks only: uniqueness of the name comes from the API's 409.
export const productSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, "A product needs a name")
    .max(120, "Name must be at most 120 characters"),
  description: z.string().max(500, "Description must be at most 500 characters"),
  // Kept as text so the amount is never turned into a float.
  usdPerSeatMonth: z
    .string()
    .trim()
    .regex(/^\d{1,10}(\.\d{1,2})?$/, "Enter an amount with at most 2 decimals")
    .refine((value) => /[1-9]/.test(value), "Price must be greater than 0"),
});

export type ProductFormData = z.infer<typeof productSchema>;
