import type { BlockValue } from "@/types";

/** A block's errors: its own, and its fields' by name. */
export interface BlockErrors {
  message?: string;
  fields: Record<string, string>;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : null;

const messageOf = (value: unknown) => {
  const message = asRecord(value)?.message;
  return typeof message === "string" && message ? message : undefined;
};

/**
 * The form's errors of a block field, keyed like the value
 * (<index>.data.<field>, and so on inside blocks), by block id: the
 * editor shows them on the block, wherever it moved since.
 */
export function errorsByBlock(
  errors: unknown,
  blocks: BlockValue[],
  out = new Map<string, BlockErrors>(),
): Map<string, BlockErrors> {
  const list = asRecord(errors);

  if (!list) {
    return out;
  }

  blocks.forEach((block, index) => {
    const entry = asRecord(list[index]);

    if (!entry) {
      return;
    }

    const found: BlockErrors = { message: messageOf(entry), fields: {} };
    const data = asRecord(entry.data);

    for (const [name, value] of Object.entries(data ?? {})) {
      const message = messageOf(value);
      const nested = block.data?.[name];

      if (message) {
        found.fields[name] = message;
      }
      if (Array.isArray(nested)) {
        errorsByBlock(value, nested as BlockValue[], out);
      }
    }

    if (found.message || Object.keys(found.fields).length) {
      out.set(block.id, found);
    }
  });

  return out;
}
