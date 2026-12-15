/**
 * Types for custom widgets, formats and block previews in Django
 * Content Studio.
 *
 * Copy this file into your project (it ships with the package at
 * content_studio/static/content_studio/runtime/content-studio.d.ts) and
 * install @types/react of the same major version as the admin's React.
 * The admin provides "react", "react/jsx-runtime", "react-dom",
 * "@content-studio/admin" and "@content-studio/ui" at runtime: leave
 * them out of your bundle (external) and import them as usual.
 */

declare module "@content-studio/admin" {
  import type { ComponentType } from "react";

  /** The model field a widget edits or a format shows. */
  export interface CustomField {
    verbose_name: string;
    required: boolean;
    /** The Django field class, such as "CharField". */
    type: string;
    help_text?: string;
    max_length?: number;
    /** The field's choices, as [value, label] pairs. */
    choices?: [string, string][];
    readonly?: boolean;
    [key: string]: unknown;
  }

  export interface CustomWidgetProps<
    Value = unknown,
    Options = Record<string, unknown>,
  > {
    /** The field's current value; null when empty. */
    value: Value | null;
    /** Reports a new value to the form. */
    onChange(value: Value | null): void;
    /** What the Python class's get_options() returned. */
    options: Options;
    field: CustomField;
    /** The field's name on the model. */
    name: string;
    /** Give it to your input so the field's label points to it. */
    id?: string;
    "aria-describedby"?: string;
    "aria-invalid"?: boolean;
    /** The message set with setError, or null. */
    error: string | null;
    /**
     * Marks what the editor typed as not savable (a message), or valid
     * again (null). While set, Save is blocked and the message shows
     * under the field; the value you report with onChange is kept.
     */
    setError(message: string | null): void;
  }

  export interface CustomFormatProps<
    Value = unknown,
    Options = Record<string, unknown>,
  > {
    value: Value | null;
    options: Options;
    /** The model field, when the column is one (not a studio method). */
    field?: CustomField;
    /** A table cell, or a read-only field on the edit page (more room). */
    display: "cell" | "field";
    /** What to show for an empty value, such as "-". */
    emptyValue?: string | null;
  }

  /** Registers a CustomWidget's component under its component name. */
  export function registerWidget<
    Value = unknown,
    Options = Record<string, unknown>,
  >(
    name: string,
    component: ComponentType<CustomWidgetProps<Value, Options>>,
  ): void;

  /** Registers a CustomFormat's component under its component name. */
  export function registerFormat<
    Value = unknown,
    Options = Record<string, unknown>,
  >(
    name: string,
    component: ComponentType<CustomFormatProps<Value, Options>>,
  ): void;

  /** A block, as the block editor previews it. */
  export interface CustomBlock<Data = Record<string, unknown>> {
    id: string;
    /** The block type's name. */
    type: string;
    /** The block's field values, by field name. */
    data: Data;
  }

  export interface CustomBlockPreviewProps<
    Data = Record<string, unknown>,
    Options = Record<string, unknown>,
  > {
    block: CustomBlock<Data>;
    /** What the Python class's get_options() returned. */
    options: Options;
  }

  /** Registers a CustomBlockPreview's component under its component name. */
  export function registerBlockPreview<
    Data = Record<string, unknown>,
    Options = Record<string, unknown>,
  >(
    name: string,
    component: ComponentType<CustomBlockPreviewProps<Data, Options>>,
  ): void;

  /** The editor's language in the admin, such as "en" or "pt-BR". */
  export function useLanguage(): string;
}

declare module "@content-studio/ui" {
  import type { ComponentProps, ComponentType, ReactNode } from "react";

  type Element<P = Record<string, unknown>> = ComponentType<
    P & { className?: string; children?: ReactNode }
  >;

  export const Input: Element<ComponentProps<"input">>;
  export const Textarea: Element<ComponentProps<"textarea">>;
  export const Button: Element<
    ComponentProps<"button"> & {
      variant?:
        "default" | "destructive" | "outline" | "secondary" | "ghost" | "link";
      size?:
        | "default"
        | "xs"
        | "sm"
        | "lg"
        | "icon"
        | "icon-xs"
        | "icon-sm"
        | "icon-lg";
      asChild?: boolean;
    }
  >;
  export const Badge: Element<
    ComponentProps<"span"> & {
      variant?: "default" | "secondary" | "destructive" | "outline";
      tone?: "gray" | "blue" | "green" | "yellow" | "red" | "purple";
    }
  >;
  export const Checkbox: Element<{
    id?: string;
    checked?: boolean | "indeterminate";
    onCheckedChange?(checked: boolean | "indeterminate"): void;
    disabled?: boolean;
  }>;
  export const Switch: Element<{
    id?: string;
    checked?: boolean;
    onCheckedChange?(checked: boolean): void;
    disabled?: boolean;
  }>;
  export const Spinner: Element;
  export const Illustration: Element<{
    name:
      | "content"
      | "results"
      | "media"
      | "notifications"
      | "backups"
      | "activity"
      | "email"
      | "unavailable"
      | "invite"
      | "password"
      | "two-factor"
      | "new-login"
      | "email-changed"
      | "test"
      | "digest";
    className?: string;
  }>;

  export const Select: Element<{
    value?: string;
    defaultValue?: string;
    onValueChange?(value: string): void;
    disabled?: boolean;
  }>;
  export const SelectTrigger: Element<ComponentProps<"button">>;
  export const SelectValue: Element<{ placeholder?: ReactNode }>;
  export const SelectContent: Element;
  export const SelectGroup: Element;
  export const SelectLabel: Element;
  export const SelectItem: Element<{ value: string; disabled?: boolean }>;
  export const SelectSeparator: Element;

  export const Tooltip: Element<{
    open?: boolean;
    onOpenChange?(open: boolean): void;
  }>;
  export const TooltipTrigger: Element<{ asChild?: boolean }>;
  export const TooltipContent: Element<{
    side?: "top" | "right" | "bottom" | "left";
  }>;

  export const Popover: Element<{
    open?: boolean;
    onOpenChange?(open: boolean): void;
  }>;
  export const PopoverTrigger: Element<{ asChild?: boolean }>;
  export const PopoverAnchor: Element<{ asChild?: boolean }>;
  export const PopoverContent: Element<{ align?: "start" | "center" | "end" }>;

  export const Dialog: Element<{
    open?: boolean;
    onOpenChange?(open: boolean): void;
  }>;
  export const DialogTrigger: Element<{ asChild?: boolean }>;
  export const DialogContent: Element;
  export const DialogHeader: Element;
  export const DialogFooter: Element;
  export const DialogTitle: Element;
  export const DialogDescription: Element;
  export const DialogClose: Element<{ asChild?: boolean }>;

  /** Shows a toast, like the admin's own notices. */
  export const toast: {
    (message: ReactNode): string | number;
    success(message: ReactNode): string | number;
    error(message: ReactNode): string | number;
    info(message: ReactNode): string | number;
    warning(message: ReactNode): string | number;
  };
}
