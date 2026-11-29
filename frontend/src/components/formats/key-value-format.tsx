import { ChipList } from "./chip-list";

/** A dict as "key: value" pills: the first three, then "+N". */
export function KeyValueFormat({ value }: { value: unknown }) {
  const labels =
    value && typeof value === "object" && !Array.isArray(value)
      ? Object.entries(value).map(([key, text]) =>
          text == null || text === "" ? key : `${key}: ${String(text)}`,
        )
      : [];

  return <ChipList labels={labels} />;
}
