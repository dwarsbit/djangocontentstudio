import { NodeSelection } from "@tiptap/pm/state";
import {
  NodeViewContent,
  type NodeViewProps,
  NodeViewWrapper,
} from "@tiptap/react";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import {
  PiCaretDownBold,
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
import { startDrag } from "./drag";
import type { BlockErrors } from "./errors";
import {
  blockFieldsOf,
  partsOf,
  richFieldsOf,
  styleAttributesOf,
  UNKNOWN_BLOCK,
} from "./schema";

/**
 * A block in the editor, drawn like the page: no header. Its rich text
 * fields and lists (its parts) are edited in place; a block without
 * parts shows its preview or summary. Hovering it shows a tab with its
 * icon and name (also the drag handle) and, on the other corner, its
 * settings and actions. A title field is typed in place above the parts,
 * which then fold away under a caret.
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
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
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
  const parts = definition && !isUnknown ? partsOf(definition) : [];
  const richParts = definition ? richFieldsOf(definition) : [];
  const titleField = definition?.title_field ?? null;
  const settingsFields = definition
    ? Object.keys(definition.fields).filter(
        (name) => !parts.includes(name) && name !== titleField,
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
  const isLine = preview === "line" && !!definition && !isContainer;
  // A quiet panel for blocks that hold content of their own; layout
  // blocks (columns, a titled section) draw only what they hold.
  const look = isLine
    ? "cs-block-line"
    : titleField || (isContainer && richParts.length === 0)
      ? "cs-block-plain"
      : "cs-block-panel";

  const fieldErrors = Object.entries(errors?.fields ?? {}).filter(
    ([name]) => !definition || !blockFieldsOf(definition).includes(name),
  );
  const hasErrors = !!errors?.message || fieldErrors.length > 0;
  // Errors of fields typed in place: under the block (the others show
  // in the settings).
  const inlineErrors = fieldErrors.filter(
    ([name]) => richParts.includes(name) || name === titleField,
  );

  const actions = editable && pos !== undefined && (
    <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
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
      open={settingsOpen}
      onOpenChange={setSettingsOpen}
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

  const select = () => {
    if (pos === undefined) {
      return;
    }
    const { view } = editor;

    view.dispatch(
      view.state.tr.setSelection(NodeSelection.create(view.state.doc, pos)),
    );
    view.focus();
  };

  const chrome = (
    <div
      contentEditable={false}
      className="cs-block-chrome"
      data-open={settingsOpen || menuOpen ? "" : undefined}
    >
      <button
        type="button"
        draggable={editable}
        className={cn(
          // Never under the actions on the right, however narrow the block.
          "cs-block-tab absolute left-2 -top-3 z-10 h-6 max-w-[calc(100%-5.5rem)] flex items-center gap-1.5 rounded-md border bg-card px-2 text-xs font-medium shadow-xs select-none outline-none",
          editable && "cursor-grab active:cursor-grabbing",
          "focus-visible:ring-2 focus-visible:ring-ring",
          hasErrors && "border-destructive text-destructive",
        )}
        aria-label={t("widgets.block_editor.drag_block", { block: label })}
        onDragStart={(event) => {
          const dom = pos === undefined ? null : editor.view.nodeDOM(pos);

          if (pos !== undefined && dom instanceof HTMLElement) {
            startDrag(editor.view, { pos, dom }, event);
          }
        }}
        onClick={select}
      >
        {definition && !isUnknown ? (
          <BlockIcon
            icon={definition.icon}
            className="text-xs size-3 shrink-0 text-muted-foreground"
          />
        ) : (
          <PiWarningBold aria-hidden className="size-3 shrink-0" />
        )}
        <span className="truncate">{label}</span>
      </button>
      {(settings || actions) && (
        <div className="absolute right-2 -top-3.5 z-10 flex items-center rounded-md border bg-card p-px shadow-xs">
          {settings}
          {actions}
        </div>
      )}
    </div>
  );

  return (
    <NodeViewWrapper
      className={cn(
        "cs-block relative",
        look,
        selected && "cs-selected",
        hasErrors && "cs-error",
      )}
      // Choice and boolean values first: the editor's own come last.
      {...(isUnknown ? {} : styleAttributesOf(definition, data))}
      data-block-id={id}
      data-block-type={type}
      data-testid="editor-block"
    >
      {chrome}
      {titleField && definition && (
        <div
          contentEditable={false}
          className="flex items-center gap-1 py-0.5 select-none"
        >
          {isContainer && (
            <button
              type="button"
              className="size-6 shrink-0 flex items-center justify-center rounded-md text-muted-foreground hover:bg-foreground/5 hover:text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-expanded={!collapsed}
              aria-label={t(
                collapsed
                  ? "widgets.block_widget.expand"
                  : "widgets.block_widget.collapse",
                { block: label },
              )}
              onClick={() => setCollapsed(!collapsed)}
            >
              <PiCaretDownBold
                className={cn(
                  "size-3.5 transition-transform",
                  collapsed && "-rotate-90",
                )}
              />
            </button>
          )}
          <input
            type="text"
            className="flex-1 min-w-0 bg-transparent text-base font-semibold outline-none placeholder:text-muted-foreground placeholder:font-normal"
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
        </div>
      )}
      {!isContainer && (
        <div
          contentEditable={false}
          className="select-none"
          onDoubleClick={() => settings && setSettingsOpen(true)}
        >
          {preview && definition ? (
            <BlockPreviewBody
              preview={preview}
              definition={definition}
              block={block}
            />
          ) : (
            <div className="flex items-center gap-2 text-sm min-h-6">
              {definition && !isUnknown ? (
                <BlockIcon
                  icon={definition.icon}
                  className="text-sm size-3.5 text-muted-foreground"
                />
              ) : (
                <PiWarningBold
                  aria-hidden
                  className="size-3.5 text-muted-foreground"
                />
              )}
              <span className="font-medium shrink-0">{label}</span>
              <span className="truncate text-muted-foreground">{summary}</span>
            </div>
          )}
        </div>
      )}
      {isContainer && (
        <NodeViewContent
          className={cn(
            "cs-block-parts",
            titleField && "cs-block-body",
            collapsed && "hidden",
            layout === "columns" && node.childCount > 1 && "cs-layout-columns",
          )}
        />
      )}
      {(errors?.message || inlineErrors.length > 0) && (
        <div
          contentEditable={false}
          className="mt-2 space-y-0.5 text-sm text-destructive"
        >
          {errors?.message && <p>{errors.message}</p>}
          {inlineErrors.map(([name, message]) => (
            <p key={name}>
              {parts.length + (titleField ? 1 : 0) > 1 &&
                `${definition?.fields[name]?.verbose_name ?? name}: `}
              {message}
            </p>
          ))}
        </div>
      )}
    </NodeViewWrapper>
  );
}

/**
 * The block's fields in a popover, with the regular widgets. They edit
 * a form of their own; each change goes into the block's node.
 */
function BlockSettings({
  open,
  onOpenChange,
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
  open: boolean;
  onOpenChange(open: boolean): void;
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
  const fieldErrors = fields.filter((name) => errors?.fields[name]);

  return (
    <Popover open={open} onOpenChange={onOpenChange}>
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
