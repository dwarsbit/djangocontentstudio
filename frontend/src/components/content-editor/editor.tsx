import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import * as R from "ramda";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { type Blocker, useBlocker, useNavigate } from "react-router";
import { toast } from "sonner";
import type { z } from "zod";

import { PublishingProvider } from "@/components/publishing/publishing-controls";
import { EditorSkeleton } from "@/components/skeletons/editor-skeleton";
import { TenantInfo } from "@/components/tenant-info";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Form } from "@/components/ui/form";
import useConfirmDialog from "@/hooks/use-confirm-dialog";
import { useDiscover } from "@/hooks/use-discover";
import { useHttp } from "@/hooks/use-http";
import { usePresence } from "@/hooks/use-presence";
import { usePreferences } from "@/hooks/use-profile";
import { useRecovery } from "@/hooks/use-recovery";
import { useShowResult } from "@/hooks/use-show-result";
import { useSkeleton } from "@/hooks/use-skeleton";
import {
  changedFields,
  clashingFields,
  type EditConflict,
  getEditConflict,
  type KeptFields,
  saveBody,
  type SavedMarker,
  withoutReceived,
} from "@/lib/conflicts";
import {
  columnLanguage,
  useContentLanguageState,
} from "@/lib/content-language";
import { contentFormSchema } from "@/lib/invalid-input";
import {
  applyFieldErrors,
  getFieldErrors,
  getNonFieldErrors,
} from "@/lib/server-errors";
import { cn, getErrorMessage } from "@/lib/utils";
import type {
  ButtonResult,
  DuplicateInitial,
  EditWidth,
  FormField,
  Model,
  Resource,
} from "@/types";

import { Aside } from "./aside";
import { ConflictDialog } from "./conflict-dialog";
import { fieldLabel, useSaverName } from "./conflict-names";
import { ContentLanguageProvider } from "./content-language";
import { getMainColumnWidth } from "./edit-width";
import { EditorReadOnlyContext } from "./editor-read-only";
import { type EditorSave, EditorSaveContext } from "./editor-save";
import { Header } from "./header";
import { Main } from "./main";
import { NewerSaveBanner } from "./newer-save-banner";
import { Prepopulate } from "./prepopulate";
import { RecoveryBanner } from "./recovery-banner";
import { ResourcePathContext } from "./resource-path";
import type { SaveMode } from "./save-button";
import { saveFromKeyboard, useSaveShortcut } from "./save-shortcut";

export function Editor({
  modelLabel,
  dialog = false,
  ...props
}: {
  modelLabel: string;
  // Whether the editor renders inside a Dialog (inline creation). Routed
  // editors get the navigation guard and a plain page title instead.
  dialog?: boolean;
  id?: string | null;
  inlineOf?: string;
  initialValues?: Record<string, unknown>;
  // Starting values of a create form that stay visible and editable
  // (initialValues are fixed and hidden), such as the search text a
  // relation picker creates an object from.
  prefill?: Record<string, unknown>;
  // The create form's prepopulated fields; defaults to the model's
  // studio (inlines pass their own).
  prepopulatedFields?: Record<string, string[]>;
  // The header's components; defaults to the model's studio (inline
  // rows pass their inline's).
  headerComponents?: FormField[];
  // The width of the page; defaults to the model's studio (inline
  // dialogs pass their inline's).
  width?: EditWidth;
  // Show the object without saving: every field read-only.
  readOnly?: boolean;
  canDelete?: boolean;
  // Create a duplicate of this object: the create form starts with the
  // object's copied values, and saving copies its inlines along.
  duplicateOf?: string | null;
  // Opens a duplicate of the object; the header offers Duplicate when
  // the studio allows it.
  onDuplicate?: (id: string) => void;
  onCreated?: (id: string) => void;
  onSave?: (saved?: Resource) => void;
  // Opens an empty create form: the Save menu then offers Save and add
  // another (with add permission).
  onAddAnother?: VoidFunction;
  onClose?: VoidFunction;
  onDelete?: VoidFunction;
}) {
  const { data: discover } = useDiscover();
  const model = discover?.models.find(R.whereEq({ label: modelLabel }));

  return model ? <EditorForm model={model} dialog={dialog} {...props} /> : null;
}

function EditorForm({
  model,
  id,
  inlineOf,
  dialog = false,
  initialValues = {},
  prefill = {},
  prepopulatedFields,
  headerComponents,
  width,
  readOnly = false,
  canDelete,
  duplicateOf,
  onDuplicate,
  onCreated,
  onDelete,
  onSave,
  onAddAnother,
  onClose,
}: {
  model: Model;
  id?: string | null;
  inlineOf?: string;
  dialog?: boolean;
  initialValues?: Record<string, unknown>;
  // Starting values of a create form that stay visible and editable
  // (initialValues are fixed and hidden), such as the search text a
  // relation picker creates an object from.
  prefill?: Record<string, unknown>;
  // The create form's prepopulated fields; defaults to the model's
  // studio (inlines pass their own).
  prepopulatedFields?: Record<string, string[]>;
  // The header's components; defaults to the model's studio (inline
  // rows pass their inline's).
  headerComponents?: FormField[];
  // The width of the page; defaults to the model's studio (inline
  // dialogs pass their inline's).
  width?: EditWidth;
  // Show the object without saving: every field read-only.
  readOnly?: boolean;
  canDelete?: boolean;
  // Create a duplicate of this object: the create form starts with the
  // object's copied values, and saving copies its inlines along.
  duplicateOf?: string | null;
  // Opens a duplicate of the object; the header offers Duplicate when
  // the studio allows it.
  onDuplicate?: (id: string) => void;
  onCreated?: (id: string) => void;
  onSave?: (saved?: Resource) => void;
  // Opens an empty create form: the Save menu then offers Save and add
  // another (with add permission).
  onAddAnother?: VoidFunction;
  onClose?: VoidFunction;
  onDelete?: VoidFunction;
}) {
  const queryClient = useQueryClient();
  const http = useHttp();
  const { t } = useTranslation();
  const confirm = useConfirmDialog();
  const showResult = useShowResult();
  const navigate = useNavigate();
  const modelLabel = model.label;
  const isSingleton = model?.admin.is_singleton ?? false;
  // Only full edit pages have a choice of save actions.
  const preferences = usePreferences({
    enabled:
      !dialog && !inlineOf && !isSingleton && !!(onAddAnother || onClose),
  });
  // Inline models are managed through the inline endpoints of their parent,
  // not the content endpoints (which only exist for registered models).
  const resourcePath = inlineOf
    ? `/inlines/${inlineOf}/${modelLabel}`
    : `/content/${modelLabel}`;
  const isDuplicate = R.isNil(id) && !isSingleton && !R.isNil(duplicateOf);
  const [initialized, setInitialized] = useState(
    R.isNil(id) && !isSingleton && !isDuplicate,
  );
  const hiddenFields = Object.keys(initialValues);
  // Routed editors of studios that allow duplication offer Duplicate,
  // which needs add permission.
  const canDuplicate =
    !dialog &&
    !isSingleton &&
    !!onDuplicate &&
    !!model.admin.edit.duplicate &&
    model.admin.permissions.add_permission;
  const defaultValues = Object.entries(model?.fields ?? {}).reduce(
    (defaults, [key, field]) => ({ ...defaults, [key]: field.default }),
    {
      __readonly_fields__: model?.admin?.edit.readonly_fields ?? [],
    } as Record<string, unknown>,
  );

  const formSchema = contentFormSchema;
  // The content language the translated fields show; a failed save
  // switches to the language of its errors.
  const contentLanguage = useContentLanguageState(model);
  const form = useForm<Partial<Resource>>({
    resolver: zodResolver(formSchema),
    mode: "onChange",
    defaultValues: R.mergeDeepLeft(
      initialValues,
      R.mergeDeepLeft(prefill, defaultValues),
    ),
  });

  // Edit conflicts (see lib/conflicts.ts): the values the form's fields
  // were loaded with, sent with each save, and the save markers this
  // page has seen (its own saves included), so the heartbeat can tell
  // a newer save by someone else.
  const baseRef = useRef<Record<string, unknown> | null>(null);
  const [seenSaves, setSeenSaves] = useState<string[]>([]);
  const [dismissedSave, setDismissedSave] = useState<string | null>(null);
  const [loadingNewer, setLoadingNewer] = useState(false);
  const [conflict, setConflict] = useState<{
    fields: string[];
    theirs: Record<string, unknown>;
    saved: SavedMarker | null;
    // The save to repeat once resolved; null: only load the changes.
    mode: SaveMode | null;
  } | null>(null);
  const saveMode = useRef<SaveMode>("save");
  // The last save's own message (get_created_result) was shown.
  const resultShown = useRef(false);
  const saverName = useSaverName();
  // The fields' names as a sentence: "Title, Lead and Body".
  const fieldList = (names: string[]) => {
    const labels = names.map((name) => fieldLabel(model, name));

    return labels.length < 2
      ? (labels[0] ?? "")
      : t("recovery.list", {
          items: labels.slice(0, -1).join(", "),
          last: labels.at(-1),
        });
  };

  // The form now holds data as loaded or saved: it is the new base.
  function loaded(data: Resource, base?: Record<string, unknown>) {
    baseRef.current = base ?? withoutReceived(data);
    const token = data.__saved__;

    if (typeof token === "string") {
      setSeenSaves((tokens) => R.union(tokens, [token]));
    }
  }

  // eslint-disable-next-line @tanstack/query/exhaustive-deps -- `initialized` is deliberately not part of the queryKey: the queryFn flips it, so including it would invalidate the entry on every fetch
  const { data: resource } = useQuery({
    enabled: !R.isNil(id) || isSingleton,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryKey: ["resources", modelLabel, id || isSingleton],
    async queryFn() {
      try {
        const { data } = await http.get(
          `${resourcePath}${isSingleton ? "" : `/${id}`}`,
        );
        if (!initialized) {
          // The API serializes integer primary keys as JSON numbers; the
          // form schema (and the rest of the app) treats ids as strings.
          form.reset(asFormValues(data));
          loaded(data);
        }
        return data;
      } catch (e: unknown) {
        throw new Error(getErrorMessage(e), { cause: e });
      } finally {
        setInitialized(true);
      }
    },
  });

  // The object's own permissions: a studio may refuse changing or
  // deleting this object while allowing the model. The editor then only
  // shows it, and offers no Delete.
  const isReadOnly = readOnly || resource?.__permissions__?.change === false;
  const mayDelete =
    (canDelete ?? true) && resource?.__permissions__?.delete !== false;

  // A duplicate starts as a create form with the copied values; they
  // count as changes, so leaving without saving asks first.
  // eslint-disable-next-line @tanstack/query/exhaustive-deps -- as above, `initialized` only guards the one-time fill
  const { data: duplicate } = useQuery({
    enabled: isDuplicate,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryKey: ["resources", modelLabel, "duplicate", duplicateOf],
    async queryFn() {
      try {
        const { data } = await http.get<DuplicateInitial>(
          `${resourcePath}/${duplicateOf}/duplicate`,
        );
        if (!initialized) {
          for (const [key, value] of Object.entries(data.initial)) {
            form.setValue(key as Extract<keyof Resource, string>, value, {
              shouldDirty: true,
            });
          }
        }
        return data;
      } catch (e: unknown) {
        toast.error(getErrorMessage(e));
        throw new Error(getErrorMessage(e), { cause: e });
      } finally {
        setInitialized(true);
      }
    },
  });

  // Routed editors guard dirty forms: route navigation (the browser back
  // button, menu clicks) is blocked until confirmed, and a reload gets
  // the browser's own prompt. Dialog editors (inline creation) confirm
  // on their close button instead.
  //
  // The blocker reads isDirty from the last render, but a successful
  // save resets the form in the same tick as the navigation it
  // triggers — before React re-renders. A one-shot flag lets exactly
  // that navigation through.
  const isDirty = form.formState.isDirty;
  const allowNextNavigation = useRef(false);
  const blocker = useBlocker(
    dialog
      ? () => false
      : () => {
          const allowed = allowNextNavigation.current;
          allowNextNavigation.current = false;
          return !allowed && form.formState.isDirty;
        },
  );
  const promptedBlocker = useRef<Blocker | null>(null);

  useEffect(() => {
    if (blocker.state !== "blocked") {
      promptedBlocker.current = null;
      return;
    }

    // The effect runs on every render; ask once per blocked navigation.
    if (promptedBlocker.current === blocker) {
      return;
    }

    promptedBlocker.current = blocker;

    confirm({ description: t("editor.unsaved_alert") }).then((confirmed) => {
      if (confirmed) {
        blocker.proceed();
      } else {
        blocker.reset();
      }
    });
  });

  useEffect(() => {
    if (dialog) {
      return;
    }

    const handler = (event: BeforeUnloadEvent) => {
      if (isDirty) {
        event.preventDefault();
      }
    };

    window.addEventListener("beforeunload", handler);

    return () => window.removeEventListener("beforeunload", handler);
  }, [dialog, isDirty]);

  // Unsaved changes are kept in this browser while they are made, and
  // offered back when the page opens again. Only full pages: dialogs
  // and inline rows confirm on close, and duplicates or prefilled create
  // forms start from other values.
  const recovery = useRecovery({
    form,
    model,
    id: isSingleton ? "singleton" : id,
    enabled:
      !dialog &&
      !inlineOf &&
      !isDuplicate &&
      R.isEmpty(prefill) &&
      R.isEmpty(initialValues) &&
      model.admin.edit.recover_changes !== false,
    ready: initialized && (R.isNil(id) && !isSingleton ? true : !!resource),
  });

  // Who else has the object open; routed editors of saved objects
  // announce the user too. Inline rows live on their parent's page.
  const heartbeat = usePresence({
    model,
    id: resource?.id,
    editing: isDirty && !isReadOnly,
    enabled: !dialog && !inlineOf,
  });
  const presence = heartbeat.users;
  // Someone else saved the object since this page loaded or saved it.
  const newerSave =
    heartbeat.saved?.token &&
    !seenSaves.includes(heartbeat.saved.token) &&
    heartbeat.saved.token !== dismissedSave
      ? heartbeat.saved
      : null;

  /**
   * Load a newer version of the object into the form: fields this
   * editor did not change take the newer values, changed ones stay.
   * Fields both changed (the newer value differs from the base and from
   * the editor's) are offered in the conflict dialog; until resolved,
   * they keep the old base, so a save still refuses them.
   */
  async function loadNewer(
    saved: SavedMarker | null,
    mode: SaveMode | null,
    clashes: string[] = [],
  ) {
    const objectId = form.getValues("id");
    const { data: newer } = await http.get<Resource>(
      `${resourcePath}${isSingleton ? "" : `/${objectId}`}`,
    );
    const values = form.getValues() as Record<string, unknown>;
    const defaults = (form.formState.defaultValues ?? {}) as Record<
      string,
      unknown
    >;
    const changed = changedFields(values, defaults);
    const base = baseRef.current ?? defaults;
    const clashing = R.union(
      clashes,
      clashingFields(changed, values, base, newer),
    );

    queryClient.setQueryData(
      ["resources", modelLabel, id || isSingleton],
      newer,
    );
    form.reset(asFormValues(newer));

    for (const name of changed) {
      form.setValue(name as Extract<keyof Resource, string>, values[name], {
        shouldDirty: true,
      });
    }

    loaded(newer, {
      ...withoutReceived(newer),
      ...R.pick(clashing, base),
    });

    if (clashing.length) {
      setConflict({
        fields: clashing,
        theirs: R.pick(clashing, newer),
        saved,
        mode,
      });
    } else if (mode === null) {
      toast.success(
        saved?.own
          ? t("conflicts.loaded_own")
          : t("conflicts.loaded", { name: saverName(saved) }),
      );
    }

    return clashing;
  }

  async function getNewerSave() {
    setLoadingNewer(true);

    try {
      await loadNewer(newerSave, null);

      // The loaded object is at least as new as that save, also when
      // its response carries no marker of its own.
      const token = newerSave?.token;

      if (token) {
        setSeenSaves((tokens) => R.union(tokens, [token]));
      }
    } catch (e: unknown) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoadingNewer(false);
    }
  }

  // The editor chose per clashing field: theirs, or mine.
  function resolveConflict(mine: string[]) {
    if (!conflict) {
      return;
    }

    for (const name of conflict.fields) {
      if (!mine.includes(name)) {
        form.setValue(
          name as Extract<keyof Resource, string>,
          conflict.theirs[name] as never,
          { shouldDirty: true },
        );
      }
    }

    // Resolved: the newer values are the base now.
    baseRef.current = {
      ...(baseRef.current ?? {}),
      ...R.pick(conflict.fields, conflict.theirs),
    };

    const { mode } = conflict;
    setConflict(null);

    if (mode !== null) {
      saveWith(mode).catch(() => {
        // Errors are already surfaced by the save flow.
      });
    }
  }

  const { mutateAsync: save, isPending } = useMutation({
    async mutationFn(values: Partial<Resource>) {
      // Saving a duplicate names its source, whose inlines are copied
      // along.
      const query = isDuplicate
        ? `?duplicate_of=${encodeURIComponent(duplicateOf!)}`
        : "";
      // A save of a saved object says what the form was loaded with and
      // what the editor changed (see lib/conflicts.ts).
      const body = values.id
        ? saveBody(
            values,
            baseRef.current,
            changedFields(
              form.getValues() as Record<string, unknown>,
              (form.formState.defaultValues ?? {}) as Record<string, unknown>,
            ),
          )
        : values;
      const { data } = await http[values.id ? "put" : "post"]<Resource>(
        `${resourcePath}${values.id ? `/${values.id}` : query}`,
        body,
      );

      return data;
    },
    async onSuccess() {
      await queryClient.invalidateQueries({
        queryKey: ["resources", modelLabel],
      });
      // The Activity card shows the save.
      await queryClient.invalidateQueries({
        queryKey: ["activity", modelLabel],
      });
    },
  });

  // The save's errors that belong to no field (the model's clean(), a
  // unique set), shown above the form until the next save.
  const [nonFieldErrors, setNonFieldErrors] = useState<string[]>([]);
  const nonFieldErrorsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (nonFieldErrors.length) {
      nonFieldErrorsRef.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [nonFieldErrors]);

  // `leaving`: the save leaves the object (add another, close), so a
  // create does not open the new object first.
  async function onSubmit(values: z.infer<typeof formSchema>, leaving = false) {
    setNonFieldErrors([]);
    resultShown.current = false;

    try {
      const { __result__: result, ...saved } = (await save(
        values,
      )) as Resource & {
        __result__?: ButtonResult;
      };

      // What the studio's get_created_result reports, shown once.
      if (result) {
        showResult(result);
        resultShown.current = !!result.message;
      }

      // The saved data becomes the form's new baseline: the form is
      // pristine again, and a create learns its id for later saves.
      const savedId = saved?.id != null ? String(saved.id) : values.id;
      const savedResource = withoutReceived({
        ...values,
        ...saved,
        id: savedId,
      }) as Resource;
      const kept = saved.__kept__ as KeptFields | undefined;

      form.reset(savedResource);
      loaded(saved as Resource);
      recovery.clear();

      // Fields only someone else changed kept their values.
      if (kept?.fields.length) {
        toast.info(
          t("conflicts.kept", {
            count: kept.fields.length,
            name: saverName(kept.saved),
            fields: fieldList(kept.fields),
          }),
        );
      }

      if (!values.id && savedId != null && !leaving) {
        // The navigation this triggers must pass the guard despite the
        // stale dirty state from the last render.
        allowNextNavigation.current = true;
        onCreated?.(String(savedId));
      }

      return savedResource;
    } catch (e: unknown) {
      const editConflict: EditConflict | null = getEditConflict(e);

      if (editConflict) {
        // Both changed fields: load the newer version and ask.
        try {
          await loadNewer(
            editConflict.saved,
            saveMode.current,
            Object.keys(editConflict.conflicts),
          );
        } catch (loadError: unknown) {
          toast.error(getErrorMessage(loadError));
        }
        throw e;
      }

      if (values.id && axios.isAxiosError(e) && e.response?.status === 404) {
        toast.error(t("conflicts.gone", { object: model.verbose_name }));
        throw e;
      }

      if (applyFieldErrors(e, form.setError as never)) {
        const messages = getNonFieldErrors(e);
        // A translation that failed in another language than the shown
        // one: show that language, so its message is in view.
        const errored = Object.keys(getFieldErrors(e) ?? {}).map((key) =>
          columnLanguage(contentLanguage.config, key),
        );

        if (
          errored.length > 0 &&
          !errored.includes(contentLanguage.language) &&
          errored[0]
        ) {
          contentLanguage.setLanguage(errored[0]);
        }

        setNonFieldErrors(messages);
        toast.error(
          <div>
            <div>
              {t(
                messages.length
                  ? "editor.non_field_validation_error_title"
                  : "editor.field_validation_error_title",
              )}
            </div>
            <div className="font-normal text-muted-foreground">
              {t(
                messages.length
                  ? "editor.non_field_validation_error_description"
                  : "editor.field_validation_error_description",
              )}
            </div>
          </div>,
        );
      } else {
        toast.error(getErrorMessage(e));
      }
      throw e;
    }
  }

  // Full edit pages split Save: save and add another (with add
  // permission), save and close. Dialogs, inline rows and singletons
  // only save.
  const isPage = !dialog && !inlineOf && !isSingleton;
  const saveOptions = {
    addAnother:
      isPage && !!onAddAnother && model.admin.permissions.add_permission,
    close: isPage && !!onClose,
    // The button's action, chosen on the profile.
    defaultMode: preferences.save_action,
  };

  async function saveWith(mode: SaveMode = "save") {
    const isCreate = !form.getValues("id");
    const saved = await saveAndReport(mode);

    // Save stays on the object: say it worked, unless the studio's own
    // message already did. Leaving saves say so themselves.
    if (saved && mode === "save" && !resultShown.current) {
      toast.success(
        t(isCreate ? "editor.created" : "editor.saved", {
          object: saved.__str__ || model.verbose_name,
        }),
      );
    }
  }

  // Saves; resolves the saved object, or null when nothing was saved.
  async function saveAndReport(
    mode: SaveMode = "save",
  ): Promise<Resource | null> {
    const leaving = mode !== "save";
    const isCreate = !form.getValues("id");
    saveMode.current = mode;
    // handleSubmit resolves without saving when a value is invalid:
    // only a save that happened is reported, so an inline dialog stays
    // open on the field's message.
    let saved: Resource | null = null;

    await form.handleSubmit(async (values) => {
      saved = await onSubmit(values, leaving);
    })();

    if (!saved) {
      return null;
    }

    onSave?.(saved);

    if (leaving) {
      // The page changes: say what was saved, with a way back to it.
      const { id: savedId, __str__: name } = saved as Resource;

      toast.success(
        t(isCreate ? "editor.created" : "editor.saved", {
          object: name || model.verbose_name,
        }),
        savedId != null
          ? {
              action: {
                label: t("editor.open"),
                onClick: () =>
                  navigate(
                    `/content/${modelLabel}/${encodeURIComponent(String(savedId))}`,
                  ),
              },
            }
          : undefined,
      );
      // The form was reset, but the guard still sees the last render.
      allowNextNavigation.current = true;

      if (mode === "add_another") {
        onAddAnother?.();
      } else {
        onClose?.();
      }
    }

    return saved as Resource;
  }

  // Publishing changed the object: show its new state and dates. The
  // dates are read-only on the form, so they follow too, unless that
  // would discard unsaved changes.
  async function refreshPublishing() {
    await queryClient.invalidateQueries({
      queryKey: ["resources", modelLabel],
    });
    await queryClient.invalidateQueries({
      queryKey: ["activity", modelLabel],
    });

    const data = queryClient.getQueryData<Resource>([
      "resources",
      modelLabel,
      id || isSingleton,
    ]);

    if (data && !form.formState.isDirty) {
      form.reset(asFormValues(data));
      loaded(data);
    }
  }

  // Ctrl+S (⌘S) saves from anywhere in the form, like a click on Save.
  const rootRef = useRef<HTMLDivElement>(null);
  const keyboardSave =
    initialized && !isReadOnly && !isPending
      ? () => {
          saveFromKeyboard(() => saveWith()).catch(() => {
            // Errors are already surfaced by the save flow.
          });
        }
      : null;
  useSaveShortcut(rootRef, keyboardSave);

  // For fields in focus mode: their top bar saves and says where they are.
  const editorSave: EditorSave | null = model
    ? {
        save: keyboardSave,
        dirty: isDirty,
        trail: [
          model.verbose_name_plural,
          ...(!isSingleton && resource?.__str__ ? [resource.__str__] : []),
        ],
      }
    : null;

  // The skeleton waits a moment before it shows, then stays a moment.
  const showSkeleton = useSkeleton(!initialized);

  return model && initialized && !showSkeleton ? (
    <Form {...form}>
      <ContentLanguageProvider model={model} value={contentLanguage}>
        <ResourcePathContext value={resourcePath}>
          <EditorSaveContext value={editorSave}>
            <EditorReadOnlyContext value={isReadOnly}>
              <PublishingProvider
                model={model}
                // Inline rows are published with their parent.
                resource={inlineOf ? undefined : resource}
                resourcePath={resourcePath}
                isDirty={isDirty}
                readOnly={isReadOnly}
                save={async () => !!(await saveAndReport())}
                onChanged={refreshPublishing}
              >
                {/* A duplicate's slugs are copied with a free suffix, not
              made from the copied sources again. */}
                <Prepopulate
                  model={model}
                  fields={
                    isDuplicate
                      ? {}
                      : (prepopulatedFields ??
                        model.admin?.edit.prepopulated_fields ??
                        {})
                  }
                />
                <div
                  ref={rootRef}
                  className="flex-1 flex flex-col overflow-hidden w-full"
                >
                  <TenantInfo label={model.label} />
                  <Header
                    model={model}
                    resource={resource}
                    resourcePath={resourcePath}
                    isSaving={isPending}
                    dialog={dialog}
                    components={headerComponents}
                    readOnly={isReadOnly}
                    canDelete={mayDelete}
                    presence={presence}
                    keptAt={recovery.keptAt}
                    onDuplicate={
                      canDuplicate && resource?.id != null
                        ? () => onDuplicate?.(String(resource.id))
                        : undefined
                    }
                    saveOptions={saveOptions}
                    onSave={saveWith}
                    onDelete={() => {
                      // The changes died with the object; leaving must not
                      // trigger the navigation guard.
                      form.reset();
                      recovery.clear();
                      allowNextNavigation.current = true;
                      onDelete?.();
                    }}
                    onClose={onClose}
                  />
                  <div className="@container flex flex-col items-center overflow-y-auto scrollbar">
                    {/* The sidebar sits next to the main column, and under it
                  where the editor is too narrow for both (a phone). */}
                    <div className="flex flex-col @3xl:flex-row p-6 w-full max-w-[1280px] gap-6 justify-center">
                      <div
                        className={cn(
                          "w-full @3xl:flex-1 min-w-0",
                          getMainColumnWidth(width ?? model.admin.edit.width),
                        )}
                      >
                        {newerSave && !conflict && (
                          <NewerSaveBanner
                            model={model}
                            saved={newerSave}
                            dirty={isDirty}
                            loading={loadingNewer}
                            onGet={getNewerSave}
                            onDismiss={() => setDismissedSave(newerSave.token)}
                          />
                        )}
                        {conflict && (
                          <ConflictDialog
                            open
                            model={model}
                            fields={conflict.fields}
                            theirs={conflict.theirs}
                            saved={conflict.saved}
                            confirmLabel={
                              conflict.mode === null
                                ? t("conflicts.apply")
                                : t("conflicts.save")
                            }
                            onResolve={resolveConflict}
                            onCancel={() => setConflict(null)}
                          />
                        )}
                        {recovery.offer && (
                          <RecoveryBanner
                            model={model}
                            resourcePath={resourcePath}
                            objectId={
                              resource?.id != null ? String(resource.id) : null
                            }
                            offer={recovery.offer}
                            onRestore={recovery.restore}
                            onDiscard={recovery.discard}
                          />
                        )}
                        {nonFieldErrors.length > 0 && (
                          <Alert
                            ref={nonFieldErrorsRef}
                            variant="destructive"
                            className="mb-6 scroll-mt-6"
                            data-testid="non-field-errors"
                          >
                            <AlertDescription>
                              {nonFieldErrors.length === 1 ? (
                                nonFieldErrors[0]
                              ) : (
                                <ul className="list-disc pl-4 space-y-1">
                                  {nonFieldErrors.map((message, index) => (
                                    <li key={index}>{message}</li>
                                  ))}
                                </ul>
                              )}
                            </AlertDescription>
                          </Alert>
                        )}
                        {isDuplicate && duplicate && !form.getValues("id") && (
                          <Alert className="mb-6">
                            <AlertDescription>
                              {t("editor.duplicate_notice", {
                                object: duplicate.source.__str__,
                              })}
                            </AlertDescription>
                          </Alert>
                        )}
                        <Main
                          model={model}
                          id={id}
                          hiddenFields={hiddenFields}
                        />
                      </div>
                      <div className="shrink-0 w-full @3xl:w-[320px] empty:hidden">
                        <Aside
                          model={model}
                          hiddenFields={hiddenFields}
                          commentsOn={
                            isPage && resource?.id != null
                              ? String(resource.id)
                              : null
                          }
                        />
                      </div>
                    </div>
                  </div>
                </div>
              </PublishingProvider>
            </EditorReadOnlyContext>
          </EditorSaveContext>
        </ResourcePathContext>
      </ContentLanguageProvider>
    </Form>
  ) : showSkeleton ? (
    <EditorSkeleton
      model={model}
      id={id}
      dialog={dialog}
      inline={!!inlineOf}
      width={width}
    />
  ) : (
    // A quick load shows nothing before the form.
    <div className="flex-1" />
  );
}

// The API serializes integer primary keys as JSON numbers; the form
// schema (and the rest of the app) treats ids as strings.
function asFormValues(data: Resource): Resource {
  return withoutReceived({
    ...data,
    id: data.id != null ? String(data.id) : data.id,
  }) as Resource;
}
