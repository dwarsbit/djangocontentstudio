import type { ComponentType } from "react";

/**
 * The custom widgets, formats and block previews (CustomWidget,
 * CustomFormat, CustomBlockPreview) the project's scripts registered,
 * by component name. A script registers
 * its components when it loads: the admin imports it the first time a
 * page shows one of them.
 */

export type CustomKind = "widget" | "format" | "preview";

type Registry = Record<CustomKind, Map<string, ComponentType<never>>>;

const registry: Registry = {
  widget: new Map(),
  format: new Map(),
  preview: new Map(),
};

// The scripts imported so far, by URL: each loads once.
const scripts = new Map<string, Promise<unknown>>();

// Tests swap the import for a stub.
let importScript: (url: string) => Promise<unknown> = (url) =>
  import(/* @vite-ignore */ url);

export function setScriptImporter(importer: (url: string) => Promise<unknown>) {
  importScript = importer;
  scripts.clear();
}

/** The register function of a kind, for messages. */
export const REGISTER_FUNCTIONS: Record<CustomKind, string> = {
  widget: "registerWidget",
  format: "registerFormat",
  preview: "registerBlockPreview",
};

function register(kind: CustomKind, name: unknown, component: unknown) {
  if (typeof name !== "string" || !name) {
    throw new TypeError(
      `${REGISTER_FUNCTIONS[kind]}: the name must be the component name set on the Python class.`,
    );
  }

  if (
    typeof component !== "function" &&
    (typeof component !== "object" || component === null)
  ) {
    throw new TypeError(`${name}: the component must be a React component.`);
  }

  registry[kind].set(name, component as ComponentType<never>);
}

/** Registers a CustomWidget's component under its name. */
export function registerWidget(name: string, component: ComponentType<never>) {
  register("widget", name, component);
}

/** Registers a CustomFormat's component under its name. */
export function registerFormat(name: string, component: ComponentType<never>) {
  register("format", name, component);
}

/** Registers a CustomBlockPreview's component under its name. */
export function registerBlockPreview(
  name: string,
  component: ComponentType<never>,
) {
  register("preview", name, component);
}

export function getCustomComponent(
  kind: CustomKind,
  name: string,
): ComponentType<never> | undefined {
  return registry[kind].get(name);
}

/**
 * The component of a custom widget or format, loading its script
 * first when no script registered it yet. Rejects when the script
 * fails or does not register the name.
 */
export async function loadCustomComponent(
  kind: CustomKind,
  name: string,
  script: string | undefined,
): Promise<ComponentType<never>> {
  const registered = registry[kind].get(name);

  if (registered) {
    return registered;
  }

  if (!script) {
    throw new Error(`${name} has no script to load.`);
  }

  let loading = scripts.get(script);

  if (!loading) {
    loading = importScript(script);
    scripts.set(script, loading);
    // A failed load is tried again on the next page that needs it.
    loading.catch(() => scripts.delete(script));
  }

  await loading;

  const loaded = registry[kind].get(name);

  if (!loaded) {
    throw new Error(
      `${script} loaded, but did not call ${REGISTER_FUNCTIONS[kind]}("${name}", ...).`,
    );
  }

  return loaded;
}

/** For tests: forgets every registered component and loaded script. */
export function resetCustomComponents() {
  registry.widget.clear();
  registry.format.clear();
  registry.preview.clear();
  scripts.clear();
}
