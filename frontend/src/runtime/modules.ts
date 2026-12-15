/**
 * The modules the admin shares with custom widgets, formats and block
 * previews, and
 * the names each exports. The build writes a small module per entry
 * (runtime/<file>.js, see vite.config.ts) that re-exports these names
 * from the objects installRuntime() puts on the window, and the Django
 * template maps the bare specifiers to them in an import map. So a
 * project's script imports "react" and gets the admin's own copy.
 *
 * Names listed here are public: removing one breaks projects' scripts.
 */

// Modules whose names come from the package itself, at build time.
export const PACKAGE_MODULES = {
  react: "react",
  "react/jsx-runtime": "react-jsx-runtime",
  "react/jsx-dev-runtime": "react-jsx-dev-runtime",
  "react-dom": "react-dom",
} as const;

export const ADMIN_EXPORTS = [
  "registerWidget",
  "registerFormat",
  "registerBlockPreview",
  "useLanguage",
] as const;

export const UI_EXPORTS = [
  "Badge",
  "Button",
  "Checkbox",
  "Dialog",
  "DialogClose",
  "DialogContent",
  "DialogDescription",
  "DialogFooter",
  "DialogHeader",
  "DialogTitle",
  "DialogTrigger",
  "Illustration",
  "Input",
  "Popover",
  "PopoverAnchor",
  "PopoverContent",
  "PopoverTrigger",
  "Select",
  "SelectContent",
  "SelectGroup",
  "SelectItem",
  "SelectLabel",
  "SelectSeparator",
  "SelectTrigger",
  "SelectValue",
  "Spinner",
  "Switch",
  "Textarea",
  "Tooltip",
  "TooltipContent",
  "TooltipTrigger",
  "toast",
] as const;

// Our own modules, with their exports.
export const OWN_MODULES = {
  "@content-studio/admin": { file: "admin", exports: ADMIN_EXPORTS },
  "@content-studio/ui": { file: "ui", exports: UI_EXPORTS },
} as const;

// The window property the shims read.
export const RUNTIME_GLOBAL = "__DCS_RUNTIME__";
