import type {
  FormField,
  FormLayout,
  FormSet,
  Model,
  ModelField,
  Resource,
} from "@/types";

// How a many-to-many field changes: the picked items are added to each
// object's items, removed from them, or become them.
export type BulkEditMode = "add" | "remove" | "replace";

export const BULK_EDIT_MODES: BulkEditMode[] = ["add", "remove", "replace"];

function formSetFields(formSets: FormSet[]): FormField[] {
  return formSets.flatMap((formSet) =>
    formSet.fields.flatMap((entry) =>
      "columns" in entry ? (entry as FormLayout).fields : [entry as FormField],
    ),
  );
}

/**
 * The form field the Edit dialog renders for a name: the edit page's
 * own (so its widget override applies), without its condition and its
 * dependent choices, which read other values of the edit form. A name
 * the edit form does not configure gets the model field's widget.
 */
export function getBulkEditFormField(model: Model, name: string): FormField {
  const edit = model.admin.edit;
  const configured = formSetFields([
    ...edit.main.flatMap((group) => group.formsets),
    ...edit.sidebar,
  ]).find((field) => field.type === "field" && field.name === name);

  return {
    ...(configured ?? {
      type: "field",
      name,
      label: null,
      readonly: false,
      col_span: 1,
      widget: null,
      component_id: "",
      component_type: "Text",
    }),
    when: null,
    limit_choices_to: null,
    readonly: false,
  } as FormField;
}

/**
 * The model the Edit dialog renders its widgets with: duplicate checks
 * belong to saving one object, so they are left out.
 */
export function getBulkEditModel(model: Model): Model {
  return {
    ...model,
    unique_sets: [],
    fields: Object.fromEntries(
      Object.entries(model.fields).map(([name, field]) => [
        name,
        { ...field, unique: false },
      ]),
    ),
  };
}

export interface ValueCount {
  label: string;
  count: number;
}

function valueLabel(
  field: ModelField | undefined,
  value: unknown,
  empty: string,
  yes: string,
  no: string,
): string {
  if (value === null || value === undefined || value === "") {
    return empty;
  }

  if (typeof value === "boolean") {
    return value ? yes : no;
  }

  if (typeof value === "object" && value !== null && "__str__" in value) {
    return String((value as { __str__: unknown }).__str__);
  }

  const choice = field?.choices?.find(([key]) => String(key) === String(value));

  return choice ? choice[1] : String(value);
}

/**
 * What the selected rows hold now for a field, most common first, or
 * null when the rows do not tell: the field is no column of the list,
 * holds many objects, or some selected objects are on another page.
 */
export function getCurrentValues(
  model: Model,
  key: string,
  many: boolean,
  ids: string[],
  rows: Resource[] | undefined,
  labels: { empty: string; yes: string; no: string },
): ValueCount[] | null {
  const field = model.fields[key];

  if (!rows || many) {
    return null;
  }

  const byId = new Map(rows.map((row) => [String(row.id), row]));
  const selected = ids.map((id) => byId.get(String(id)));

  if (
    selected.length === 0 ||
    selected.some((row) => row === undefined || !(key in row))
  ) {
    return null;
  }

  const counts = new Map<string, number>();

  for (const row of selected) {
    const label = valueLabel(
      field,
      (row as Record<string, unknown>)[key],
      labels.empty,
      labels.yes,
      labels.no,
    );

    counts.set(label, (counts.get(label) ?? 0) + 1);
  }

  return Array.from(counts, ([label, count]) => ({ label, count })).sort(
    (a, b) => b.count - a.count,
  );
}

// An object that refused the values, as the server names it.
export interface BulkEditFailure {
  id: string;
  __str__: string;
  errors: string[];
}
