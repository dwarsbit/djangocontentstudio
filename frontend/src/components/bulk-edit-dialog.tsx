import { useMutation, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { PiPlusBold, PiWarningCircleBold, PiXBold } from "react-icons/pi";
import { toast } from "sonner";

import { FormField } from "@/components/content-editor/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Form } from "@/components/ui/form";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useHttp } from "@/hooks/use-http";
import {
  BULK_EDIT_MODES,
  type BulkEditFailure,
  type BulkEditMode,
  getBulkEditFormField,
  getBulkEditModel,
  getCurrentValues,
} from "@/lib/bulk-edit";
import { translatedName, useContentLanguage } from "@/lib/content-language";
import { fieldLabel } from "@/lib/dependent-choices";
import {
  applyFieldErrors,
  getFieldErrors,
  getNonFieldErrors,
} from "@/lib/server-errors";
import { getErrorMessage } from "@/lib/utils";
import type { Model, Resource } from "@/types";

type Values = Record<string, unknown>;

/**
 * The bulk bar's Edit dialog: pick a field of the studio's bulk_edit,
 * set it with the edit page's widget, and save it on every selected
 * object. "Add field" sets more fields in the same save; many-to-many
 * fields add, remove or replace the picked items. The save is all or
 * nothing: when objects refuse the values, the dialog lists them and
 * nothing is saved.
 */
export function BulkEditDialog({
  open,
  onOpenChange,
  model,
  fields,
  many,
  ids,
  rows,
  onDone,
}: {
  open: boolean;
  onOpenChange(open: boolean): void;
  model: Model;
  fields: string[];
  many: string[];
  ids: string[];
  // The rows on screen, for what the selection holds now.
  rows?: Resource[];
  onDone?(): void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        {open && (
          <BulkEditForm
            model={model}
            fields={fields}
            many={many}
            ids={ids}
            rows={rows}
            onCancel={() => onOpenChange(false)}
            onSaved={() => {
              onOpenChange(false);
              onDone?.();
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function BulkEditForm({
  model,
  fields,
  many,
  ids,
  rows,
  onCancel,
  onSaved,
}: {
  model: Model;
  fields: string[];
  many: string[];
  ids: string[];
  rows?: Resource[];
  onCancel(): void;
  onSaved(): void;
}) {
  const { t } = useTranslation();
  const http = useHttp();
  const queryClient = useQueryClient();
  const { config, language } = useContentLanguage();
  const dialogModel = useMemo(() => getBulkEditModel(model), [model]);
  const form = useForm<Values>({ defaultValues: {} });
  // The picked fields, in order; null: a row whose field is not picked.
  const [picked, setPicked] = useState<(string | null)[]>([null]);
  const [modes, setModes] = useState<Record<string, BulkEditMode>>({});
  const [nonFieldErrors, setNonFieldErrors] = useState<string[]>([]);
  const [failures, setFailures] = useState<BulkEditFailure[]>([]);

  const label = (name: string) => fieldLabel(model.fields[name], name);
  // Where a field's value lives in the list's content language.
  const keyOf = (name: string) => translatedName(config, language, name).name;
  const chosen = picked.filter((name): name is string => name !== null);
  const available = fields.filter((name) => !chosen.includes(name));

  const { mutateAsync: save } = useMutation({
    async mutationFn(values: Values) {
      const { data } = await http.post(`/content/${model.label}/bulk`, {
        action: "edit",
        ids,
        data: {
          values,
          modes: Object.fromEntries(
            chosen
              .filter((name) => many.includes(name))
              .map((name) => [keyOf(name), modes[name] ?? "add"]),
          ),
        },
      });

      return data as { count: number };
    },
    async onSuccess() {
      await queryClient.invalidateQueries({
        queryKey: ["resources", model.label],
      });
    },
  });

  async function submit() {
    setNonFieldErrors([]);
    setFailures([]);

    const values = Object.fromEntries(
      chosen.map((name) => [keyOf(name), form.getValues(keyOf(name)) ?? null]),
    );

    try {
      const { count } = await save(values);

      toast.success(
        count > 0 ? t("bulk_edit.saved", { count }) : t("bulk_edit.unchanged"),
      );
      onSaved();
    } catch (e) {
      const errors = getFieldErrors(e);
      const objects = errors?.objects;

      if (Array.isArray(objects)) {
        setFailures(objects as unknown as BulkEditFailure[]);
        setNonFieldErrors(getNonFieldErrors(e));
      } else if (applyFieldErrors(e, form.setError as never)) {
        setNonFieldErrors(getNonFieldErrors(e));
      } else {
        toast.error(
          axios.isAxiosError(e) && e.response?.status === 403
            ? t("bulk_edit.forbidden")
            : getErrorMessage(e),
        );
      }
    }
  }

  return (
    <Form {...form}>
      <DialogHeader>
        <DialogTitle>{t("bulk_edit.title", { count: ids.length })}</DialogTitle>
        <DialogDescription>{t("bulk_edit.description")}</DialogDescription>
      </DialogHeader>
      <form
        id="bulk-edit-form"
        className="grid gap-5 min-w-0"
        onSubmit={form.handleSubmit(submit)}
      >
        {nonFieldErrors.length > 0 && (
          <Alert variant="destructive">
            <PiWarningCircleBold />
            <AlertDescription>
              {nonFieldErrors.map((message) => (
                <p key={message}>{message}</p>
              ))}
              {failures.length > 0 && (
                <ul className="mt-2 grid gap-1">
                  {failures.map((failure) => (
                    <li key={failure.id}>
                      <span className="font-medium">{failure.__str__}</span>
                      {": "}
                      {failure.errors.join(" ")}
                    </li>
                  ))}
                </ul>
              )}
            </AlertDescription>
          </Alert>
        )}
        {picked.map((name, index) => (
          <FieldRow
            key={name ?? `empty-${index}`}
            name={name}
            options={name ? [name, ...available] : available}
            label={label}
            removable={picked.length > 1}
            onPick={(next) =>
              setPicked((current) =>
                current.map((value, i) => (i === index ? next : value)),
              )
            }
            onRemove={() =>
              setPicked((current) => current.filter((_, i) => i !== index))
            }
          >
            {name && (
              <div className="grid gap-2 min-w-0">
                {many.includes(name) && (
                  <ToggleGroup
                    type="single"
                    variant="outline"
                    size="sm"
                    value={modes[name] ?? "add"}
                    aria-label={t("bulk_edit.mode")}
                    onValueChange={(mode) =>
                      mode &&
                      setModes((current) => ({
                        ...current,
                        [name]: mode as BulkEditMode,
                      }))
                    }
                  >
                    {BULK_EDIT_MODES.map((mode) => (
                      <ToggleGroupItem
                        key={mode}
                        value={mode}
                        className="px-2.5"
                      >
                        {t(`bulk_edit.mode_${mode}`)}
                      </ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                )}
                <FormField
                  formField={getBulkEditFormField(model, name)}
                  model={dialogModel}
                />
                <CurrentValues
                  model={model}
                  name={keyOf(name)}
                  many={many.includes(name)}
                  ids={ids}
                  rows={rows}
                />
              </div>
            )}
          </FieldRow>
        ))}
        {available.length > 0 && chosen.length === picked.length && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="justify-self-start"
            onClick={() => setPicked((current) => [...current, null])}
          >
            <PiPlusBold />
            {t("bulk_edit.add_field")}
          </Button>
        )}
      </form>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
        <Button
          type="submit"
          form="bulk-edit-form"
          disabled={chosen.length === 0}
          isLoading={form.formState.isSubmitting}
        >
          {t("bulk_edit.save", { count: ids.length })}
        </Button>
      </DialogFooter>
    </Form>
  );
}

function FieldRow({
  name,
  options,
  label,
  removable,
  onPick,
  onRemove,
  children,
}: {
  name: string | null;
  options: string[];
  label(name: string): string;
  removable: boolean;
  onPick(name: string): void;
  onRemove(): void;
  children?: React.ReactNode;
}) {
  const { t } = useTranslation();

  return (
    <div className="grid gap-3 rounded-lg border p-3 min-w-0">
      <div className="flex items-center gap-2">
        <Select value={name ?? ""} onValueChange={onPick}>
          <SelectTrigger
            className="flex-1"
            aria-label={t("bulk_edit.field")}
            size="sm"
          >
            <SelectValue placeholder={t("bulk_edit.choose_field")} />
          </SelectTrigger>
          <SelectContent>
            {options.map((option) => (
              <SelectItem key={option} value={option}>
                {label(option)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {removable && (
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={t("bulk_edit.remove_field")}
            onClick={onRemove}
          >
            <PiXBold />
          </Button>
        )}
      </div>
      {children}
    </div>
  );
}

// At most this many values are named; the rest are counted.
const MAX_NAMED = 3;

function CurrentValues({
  model,
  name,
  many,
  ids,
  rows,
}: {
  model: Model;
  name: string;
  many: boolean;
  ids: string[];
  rows?: Resource[];
}) {
  const { t } = useTranslation();
  const values = getCurrentValues(model, name, many, ids, rows, {
    empty: t("bulk_edit.empty"),
    yes: t("bulk_edit.yes"),
    no: t("bulk_edit.no"),
  });

  if (!values) {
    return null;
  }

  const text =
    values.length > MAX_NAMED + 1
      ? t("bulk_edit.different", { count: values.length })
      : values.map(({ label, count }) => `${label} (${count})`).join(", ");

  return (
    <p className="text-xs text-muted-foreground" data-testid="bulk-edit-now">
      {t("bulk_edit.now", { values: text })}
    </p>
  );
}
