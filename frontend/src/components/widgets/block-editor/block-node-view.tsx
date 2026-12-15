import {
  NodeViewContent,
  type NodeViewProps,
  NodeViewWrapper,
} from "@tiptap/react";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import {
  PiDotsThreeBold,
  PiSlidersHorizontalBold,
  PiWarningBold,
} from "react-icons/pi";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Form } from "@/components/ui/form";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { BlockFieldInput } from "@/components/widgets/block-widget/block-card";
import { BlockIcon } from "@/components/widgets/block-widget/block-icon";
import { blockSummary } from "@/components/widgets/block-widget/blocks";
import { cn } from "@/lib/utils";
import type { BlockDefinition, BlockValue, Model } from "@/types";

import { BlockPreviewBody } from "./block-preview";
import { duplicateNode, moveNode, removeNode } from "./commands";
import { definitionIn, placeAt, useBlockEditor } from "./context";
import type { BlockErrors } from "./errors";
import { blockFieldsOf, UNKNOWN_BLOCK } from "./schema";

/**
 * A block in the editor: a header with its icon, name, title and
 * actions; its preview or summary; and, for a block with block fields,
 * the lists of those fields (its slots), edited in place.
 */
export function BlockNodeView({
  node,
  editor,
  getPos,
  updateAttributes,
  selected,
}: NodeViewProps) {
  const { t } = useTranslation();
  const context = useBlockEditor();
  const pos = getPos();
  const isUnknown = node.type.name === UNKNOWN_BLOCK;
  const type = isUnknown
    ? String(node.attrs.type)
    : (context.spec.blockOfNode.get(node.type.name) ?? "");
  const place =
    pos === undefined ? null : placeAt(context, editor.state.doc, pos);
  const definition = place
    ? definitionIn(context.spec, place.field, type)
    : context.spec.definitions.get(type);
  const id = String(node.attrs.id ?? "");
  const data = (node.attrs.data ?? {}) as Record<string, unknown>;
  const block: BlockValue = { id, type, data };
  const errors = context.errors.get(id);
  const label = isUnknown
    ? t("widgets.block_widget.unknown_type", { type })
    : (definition?.verbose_name ?? type);
  const isContainer = !isUnknown && node.childCount > 0;
  const titleField = definition?.title_field ?? null;
  const settingsFields = definition
    ? Object.keys(definition.fields).filter(
        (name) =>
          !blockFieldsOf(definition).includes(name) && name !== titleField,
      )
    : [];
  const preview = definition?.preview ?? null;
  const summary =
    definition && !titleField ? blockSummary(definition, block) : "";
  const editable = !context.disabled && editor.isEditable;
  const index = pos === undefined ? 0 : editor.state.doc.resolve(pos).index();
  const count =
    pos === undefined ? 1 : editor.state.doc.resolve(pos).parent.childCount;
  const layout = definition?.layout ?? null;
  const setData = (next: Record<string, unknown>) =>
    updateAttributes({ data: next });

  const actions = editable && pos !== undefined && (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          size="icon-xs"
          variant="ghost"
          aria-label={t("widgets.block_widget.more_actions", { block: label })}
        >
          <PiDotsThreeBold />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem
          disabled={index === 0}
          onSelect={() => moveNode(editor, pos, -1)}
        >
          {t("widgets.block_editor.move_up")}
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={index === count - 1}
          onSelect={() => moveNode(editor, pos, 1)}
        >
          {t("widgets.block_editor.move_down")}
        </DropdownMenuItem>
        {!isUnknown && (
          <DropdownMenuItem onSelect={() => duplicateNode(editor, pos)}>
            {t("widgets.block_widget.duplicate")}
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem
          className="text-destructive"
          onSelect={() => removeNode(editor, pos)}
        >
          {t("widgets.block_widget.remove")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  const settings = definition && settingsFields.length > 0 && place && (
    <BlockSettings
      label={label}
      definition={definition}
      fields={settingsFields}
      block={block}
      model={context.model}
      relationPrefix={place.relationPrefix}
      errors={errors}
      disabled={!editable}
      onChange={setData}
    />
  );

  const hasErrors =
    !!errors &&
    (!!errors.message ||
      Object.keys(errors.fields).some(
        (name) => !definition || !blockFieldsOf(definition).includes(name),
      ));

  // A line: no card, the header shows on hover and when selected.
  if (preview === "line" && definition && !isContainer) {
    return (
      <NodeViewWrapper
        className={cn(
          "cs-block group/block relative my-2 rounded-md py-2",
          selected && "ring-2 ring-ring",
          hasErrors && "ring-2 ring-destructive",
        )}
        data-block-id={id}
        data-testid="editor-block"
      >
        <div
          contentEditable={false}
          className="absolute right-1 -top-3 z-10 flex items-center gap-1 rounded-md border bg-card px-1.5 py-0.5 shadow-xs opacity-0 transition-opacity group-hover/block:opacity-100 group-focus-within/block:opacity-100 pointer-coarse:opacity-100"
        >
          <BlockIcon icon={definition.icon} className="text-xs size-3" />
          <span className="text-xs font-medium">{label}</span>
          {settings}
          {actions}
        </div>
        <BlockPreviewBody
          preview={preview}
          definition={definition}
          block={block}
        />
      </NodeViewWrapper>
    );
  }

  return (
    <NodeViewWrapper
      className={cn(
        "cs-block my-3 rounded-lg border bg-card shadow-xs",
        selected && "ring-2 ring-ring",
        hasErrors && "border-destructive",
      )}
      data-block-id={id}
      data-testid="editor-block"
    >
      <div
        contentEditable={false}
        className={cn(
          "flex items-center gap-1.5 py-1.5 px-2 select-none",
          isContainer && "border-b bg-muted rounded-t-lg",
        )}
      >
        <span className="size-6 shrink-0 flex items-center justify-center rounded-md bg-accent text-accent-foreground">
          {definition && !isUnknown ? (
            <BlockIcon icon={definition.icon} className="text-sm size-3.5" />
          ) : (
            <PiWarningBold aria-hidden className="size-3.5" />
          )}
        </span>
        <span className="font-semibold text-sm shrink-0">{label}</span>
        {titleField && definition ? (
          <input
            type="text"
            className="flex-1 min-w-0 bg-transparent text-sm outline-none placeholder:text-muted-foreground border-b border-transparent focus:border-ring"
            value={typeof data[titleField] === "string" ? data[titleField] : ""}
            placeholder={
              definition.fields[titleField]?.verbose_name ??
              t("widgets.block_editor.title")
            }
            aria-label={definition.fields[titleField]?.verbose_name}
            aria-invalid={!!errors?.fields[titleField]}
            readOnly={!editable}
            maxLength={definition.fields[titleField]?.max_length}
            onChange={(event) =>
              setData({ ...data, [titleField]: event.target.value })
            }
          />
        ) : (
          <span className="flex-1 min-w-0 truncate text-sm text-muted-foreground">
            {preview ? "" : summary}
          </span>
        )}
        {settings}
        {actions}
      </div>
      {errors?.message && (
        <p
          contentEditable={false}
          className="px-3 pt-2 text-sm text-destructive"
        >
          {errors.message}
        </p>
      )}
      {preview && definition && !isContainer && (
        <BlockPreviewBody
          preview={preview}
          definition={definition}
          block={block}
          className="p-3 border-t"
        />
      )}
      {isContainer && (
        <NodeViewContent
          className={cn(
            "cs-block-slots p-3",
            layout === "columns" && node.childCount > 1 && "cs-layout-columns",
          )}
        />
      )}
    </NodeViewWrapper>
  );
}

/**
 * The block's fields in a popover, with the regular widgets. They edit
 * a form of their own; each change goes into the block's node.
 */
function BlockSettings({
  label,
  definition,
  fields,
  block,
  model,
  relationPrefix,
  errors,
  disabled,
  onChange,
}: {
  label: string;
  definition: BlockDefinition;
  fields: string[];
  block: BlockValue;
  model: Model;
  relationPrefix: string;
  errors?: BlockErrors;
  disabled: boolean;
  onChange(data: Record<string, unknown>): void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const fieldErrors = fields.filter((name) => errors?.fields[name]);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          size="icon-xs"
          variant="ghost"
          className={cn(fieldErrors.length > 0 && "text-destructive")}
          aria-label={t("widgets.block_editor.settings", { block: label })}
        >
          <PiSlidersHorizontalBold />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        className="w-96 max-h-[min(36rem,var(--radix-popover-content-available-height))] overflow-y-auto scrollbar"
        // The editor keeps its selection; the first field takes focus.
        onOpenAutoFocus={(event) => event.preventDefault()}
      >
        {open && (
          <BlockSettingsForm
            definition={definition}
            fields={fields}
            block={block}
            model={model}
            relationPrefix={relationPrefix}
            errors={errors}
            disabled={disabled}
            onChange={onChange}
          />
        )}
      </PopoverContent>
    </Popover>
  );
}

function BlockSettingsForm({
  definition,
  fields,
  block,
  model,
  relationPrefix,
  errors,
  disabled,
  onChange,
}: {
  definition: BlockDefinition;
  fields: string[];
  block: BlockValue;
  model: Model;
  relationPrefix: string;
  errors?: BlockErrors;
  disabled: boolean;
  onChange(data: Record<string, unknown>): void;
}) {
  const form = useForm<{ data: Record<string, unknown> }>({
    defaultValues: { data: block.data },
    disabled,
  });

  useEffect(() => {
    for (const [name, message] of Object.entries(errors?.fields ?? {})) {
      if (fields.includes(name)) {
        form.setError(`data.${name}`, { type: "server", message });
      }
    }
  }, [errors, fields, form]);

  // The node's latest values and update function, for the watcher.
  const latest = useRef({ data: block.data, onChange });

  useEffect(() => {
    latest.current = { data: block.data, onChange };
  });

  useEffect(() => {
    return form.subscribe({
      formState: { values: true },
      callback: ({ values }) => {
        latest.current.onChange({
          ...latest.current.data,
          ...Object.fromEntries(
            fields.map((name) => [name, values.data[name]]),
          ),
        });
      },
    });
  }, [form, fields]);

  return (
    <Form {...form}>
      <div className="space-y-5" data-testid="block-settings">
        {fields.map((name) => (
          <BlockFieldInput
            key={name}
            path={`data.${name}`}
            relationName={`${relationPrefix}.${definition.name}.${name}`}
            fieldName={name}
            block={block}
            definition={definition}
            model={model}
            depth={0}
            ancestors={[]}
          />
        ))}
      </div>
    </Form>
  );
}
