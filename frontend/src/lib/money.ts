import type { MoneyValue } from "@/types";

/** A MoneyField's value as {amount, currency}, whatever was stored. */
export function moneyValue(value: unknown): MoneyValue | null {
  if (value && typeof value === "object" && "amount" in value) {
    const { amount, currency } = value as Partial<MoneyValue>;

    return {
      amount: amount === null || amount === undefined ? "" : String(amount),
      currency: typeof currency === "string" ? currency : "",
    };
  }

  return null;
}
