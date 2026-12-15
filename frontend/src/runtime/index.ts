import * as React from "react";
import * as jsxRuntime from "react/jsx-runtime";
import * as ReactDOM from "react-dom";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Illustration } from "@/components/ui/illustration";
import { Input } from "@/components/ui/input";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

import {
  ADMIN_EXPORTS,
  PACKAGE_MODULES,
  RUNTIME_GLOBAL,
  UI_EXPORTS,
} from "./modules";
import {
  registerBlockPreview,
  registerFormat,
  registerWidget,
} from "./registry";

/** The editor's language in the admin, such as "en" or "pt-BR". */
function useLanguage(): string {
  const { i18n } = useTranslation();
  return i18n.language;
}

export const adminModule: Record<(typeof ADMIN_EXPORTS)[number], unknown> = {
  registerWidget,
  registerFormat,
  registerBlockPreview,
  useLanguage,
};

export const uiModule: Record<(typeof UI_EXPORTS)[number], unknown> = {
  Badge,
  Button,
  Checkbox,
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
  Illustration,
  Input,
  Popover,
  PopoverAnchor,
  PopoverContent,
  PopoverTrigger,
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
  Spinner,
  Switch,
  Textarea,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
  toast,
};

// The development JSX runtime, for scripts built in development mode:
// jsxDEV takes the same first three arguments as jsx.
const jsxDevRuntime = {
  Fragment: jsxRuntime.Fragment,
  jsxDEV: (type: React.ElementType, props: unknown, key?: React.Key) =>
    jsxRuntime.jsx(type, props as Record<string, unknown>, key),
};

/**
 * Puts the modules shared with custom widgets and formats on the
 * window, where the runtime/*.js shims read them. Runs before the app
 * renders, so before any custom script loads.
 */
export function installRuntime() {
  const modules: Record<string, unknown> = {
    react: React,
    "react/jsx-runtime": jsxRuntime,
    "react/jsx-dev-runtime": jsxDevRuntime,
    "react-dom": ReactDOM,
    "@content-studio/admin": adminModule,
    "@content-studio/ui": uiModule,
  };

  for (const name of Object.keys(PACKAGE_MODULES)) {
    if (!(name in modules)) {
      throw new Error(`The runtime is missing ${name}.`);
    }
  }

  (window as unknown as Record<string, unknown>)[RUNTIME_GLOBAL] = modules;
}
