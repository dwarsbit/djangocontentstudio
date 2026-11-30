import { createContext } from "react";

import { normalize } from "@/lib/conditions";
import type { ModelField } from "@/types";

/**
 * A field's options by other values of its form (limit_choices_to on
 * the server): the form fields it reads, and for a field with choices
 * the choice values per value of the field it reads. content_studio/
 * dependent_choices.py serializes it and keeps the same rules.
 */
export interface LimitChoicesTo {
  fields: string[];
  // DependentChoices: the other field's value (as text) to the choice
  // values it allows.
  choices?: Record<string, unknown[]>;
  // Fields of the related model to fill in from the form when an object
  // is created from the picker: {related field: form field}.
  prefill?: Record<string, string>;
}

/**
 * What a relation picker of a dependent field sends the relations
 * endpoint: the form values its limit reads, and where to send them.
 */
export interface DependentPicker {
  depends: Record<string, unknown>;
  relationsPath: string;
  // The create dialog's prefill from the form's values.
  prefill: Record<string, unknown>;
}

export const DependentPickerContext = createContext<DependentPicker | null>(
  null,
);

export function isEmptyValue(value: unknown): boolean {
  return (
    value === null ||
    value === undefined ||
    value === "" ||
    (Array.isArray(value) && value.length === 0)
  );
}

/** A value as the choices' keys hold it: as text. */
export function choiceKey(value: unknown): string {
  const normalized = normalize(value);

  if (normalized === null || normalized === undefined) {
    return "";
  }

  if (typeof normalized === "boolean") {
    return normalized ? "true" : "false";
  }

  return String(normalized);
}

/** The form fields a limit reads that are still empty. */
export function missingFields(
  limit: LimitChoicesTo,
  values: Record<string, unknown>,
): string[] {
  return limit.fields.filter((name) => isEmptyValue(values[name]));
}

/**
 * The choice values a DependentChoices limit allows for the form's
 * values, as text; null for a limit on a relation.
 */
export function allowedChoices(
  limit: LimitChoicesTo,
  values: Record<string, unknown>,
): Set<string> | null {
  if (!limit.choices) {
    return null;
  }

  if (missingFields(limit, values).length) {
    return new Set();
  }

  const key = choiceKey(values[limit.fields[0]]);

  return new Set((limit.choices[key] ?? []).map(choiceKey));
}

/** A field's label as the form shows it: its verbose name, capitalized. */
export function fieldLabel(field: ModelField | undefined, name: string) {
  const text = field?.verbose_name || name;

  return text.charAt(0).toUpperCase() + text.slice(1);
}
