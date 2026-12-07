import * as R from "ramda";
import { useState } from "react";
import { useFormContext } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Change } from "@/components/form-components/version-dialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { SavedMarker } from "@/lib/conflicts";
import type { Model } from "@/types";

import { fieldLabel, useSaverName } from "./conflict-names";

/**
 * The fields both the editor and someone else changed, with their value
 * and the editor's side by side. Each keeps theirs unless the editor
 * picks Use mine; nothing is saved without a choice.
 */
export function ConflictDialog({
  open,
  model,
  fields,
  theirs,
  saved,
  confirmLabel,
  onResolve,
  onCancel,
}: {
  open: boolean;
  model: Model;
  fields: string[];
  // The values someone else saved, by field.
  theirs: Record<string, unknown>;
  saved: SavedMarker | null;
  confirmLabel: string;
  // mine: the fields that keep the editor's value.
  onResolve(mine: string[]): void;
  onCancel(): void;
}) {
  const { t } = useTranslation();
  const form = useFormContext();
  const saverName = useSaverName();
  const [mine, setMine] = useState<string[]>([]);
  const name = saverName(saved, true);

  function finish(callback: VoidFunction) {
    setMine([]);
    callback();
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && finish(onCancel)}>
      <DialogContent
        className="sm:max-w-2xl max-h-[85vh] grid-rows-[auto_minmax(0,1fr)_auto]"
        data-testid="conflict-dialog"
      >
        <DialogHeader>
          <DialogTitle>
            {saved?.own
              ? t("conflicts.title_own", { object: model.verbose_name })
              : t("conflicts.title", { name, object: model.verbose_name })}
          </DialogTitle>
          <DialogDescription>
            {t("conflicts.description", { count: fields.length })}
          </DialogDescription>
        </DialogHeader>
        <div className="overflow-y-auto scrollbar -mx-6 px-6">
          <dl className="divide-y" data-testid="conflict-fields">
            {fields.map((field) => {
              const modelField = model.fields[field];
              const useMine = mine.includes(field);

              return (
                <div key={field} className="py-3 first:pt-0">
                  <dt className="flex flex-wrap items-center gap-2 mb-1.5">
                    <span className="text-sm font-medium">
                      {fieldLabel(model, field)}
                    </span>
                    <ToggleGroup
                      type="single"
                      size="sm"
                      variant="outline"
                      className="ml-auto"
                      value={useMine ? "mine" : "theirs"}
                      onValueChange={(value) =>
                        value &&
                        setMine((names) =>
                          value === "mine"
                            ? R.union(names, [field])
                            : R.without([field], names),
                        )
                      }
                    >
                      <ToggleGroupItem
                        value="theirs"
                        className="px-2.5"
                        data-testid={`keep-theirs-${field}`}
                      >
                        {t("conflicts.keep_theirs")}
                      </ToggleGroupItem>
                      <ToggleGroupItem
                        value="mine"
                        className="px-2.5"
                        data-testid={`use-mine-${field}`}
                      >
                        {t("conflicts.use_mine")}
                      </ToggleGroupItem>
                    </ToggleGroup>
                  </dt>
                  <dd className="min-w-0">
                    {modelField ? (
                      <Change
                        field={modelField}
                        before={theirs[field]}
                        after={form.getValues(field)}
                      />
                    ) : (
                      <p className="text-sm break-words">
                        {JSON.stringify(form.getValues(field))}
                      </p>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
          <p className="text-xs text-muted-foreground mt-2">
            {t("conflicts.legend")}
          </p>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => finish(onCancel)}>
            {t("conflicts.cancel")}
          </Button>
          <Button
            data-testid="conflict-confirm"
            onClick={() => {
              const chosen = mine;
              finish(() => onResolve(chosen));
            }}
          >
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
