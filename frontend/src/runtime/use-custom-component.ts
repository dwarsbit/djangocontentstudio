import { type ComponentType, useEffect, useState } from "react";

import { reportBrowserIssue } from "@/lib/devtools";

import {
  type CustomKind,
  getCustomComponent,
  loadCustomComponent,
} from "./registry";

type State =
  | { status: "ready"; component: ComponentType<never> }
  | { status: "loading" }
  | { status: "failed" };

// Each failing component is reported once, not once per table cell.
const reported = new Set<string>();

function label(kind: CustomKind, name: string) {
  return `Custom ${kind} "${name}"`;
}

export function reportCustomFailure(
  kind: CustomKind,
  name: string,
  error: unknown,
  stack = "",
) {
  const message = error instanceof Error ? error.message : String(error);
  const key = `${kind}:${name}:${message}`;

  if (reported.has(key)) return;
  reported.add(key);

  console.error(`${label(kind, name)} failed:`, error);
  reportBrowserIssue({
    level: "error",
    title: `${label(kind, name)} failed`,
    message,
    hint: `Check the ${kind}'s script: it must call register${
      kind === "widget" ? "Widget" : "Format"
    }("${name}", ...) and import only the modules the admin provides.`,
    stack: stack || (error instanceof Error ? (error.stack ?? "") : ""),
  });
}

/**
 * The component of a custom widget or format: registered already, or
 * loaded from its script on first use.
 */
export function useCustomComponent(
  kind: CustomKind,
  name: string | undefined,
  script: string | undefined,
): State {
  const initial = (): State => {
    const registered = name ? getCustomComponent(kind, name) : undefined;
    return registered
      ? { status: "ready", component: registered }
      : { status: name ? "loading" : "failed" };
  };
  const [state, setState] = useState<State>(initial);
  const [loaded, setLoaded] = useState({ name, script });

  // A different component: start over.
  if (loaded.name !== name || loaded.script !== script) {
    setLoaded({ name, script });
    setState(initial());
  }

  useEffect(() => {
    if (!name) {
      reportCustomFailure(
        kind,
        "?",
        new Error("The config names no component."),
      );
      return;
    }
    if (getCustomComponent(kind, name)) return;

    let current = true;

    loadCustomComponent(kind, name, script).then(
      (component) => {
        if (current) setState({ status: "ready", component });
      },
      (error: unknown) => {
        reportCustomFailure(kind, name, error);
        if (current) setState({ status: "failed" });
      },
    );

    return () => {
      current = false;
    };
  }, [kind, name, script]);

  return state;
}
