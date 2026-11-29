import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FormatRenderer } from "@/components/formats/renderer";
import { WidgetRenderer } from "@/components/widgets/renderer";
import { findInvalidInput, InvalidInput } from "@/lib/invalid-input";
import { adminModule, installRuntime, uiModule } from "@/runtime";
import { ADMIN_EXPORTS, RUNTIME_GLOBAL, UI_EXPORTS } from "@/runtime/modules";
import {
  registerFormat,
  registerWidget,
  resetCustomComponents,
  setScriptImporter,
} from "@/runtime/registry";
import {
  FieldFormat,
  FieldType,
  FieldWidget,
  type FormatConfig,
  type Model,
  type WidgetConfig,
} from "@/types";

const useAdminInfoMock = vi.hoisted(() => vi.fn());
const reportMock = vi.hoisted(() => vi.fn());

vi.mock("@/lib/devtools", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  reportBrowserIssue: reportMock,
}));

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: useAdminInfoMock,
}));

const model = {
  label: "blog.article",
  fields: { handle: { type: FieldType.CharField, verbose_name: "handle" } },
} as unknown as Model;

function widget(component: string, options?: Record<string, unknown>) {
  return {
    name: FieldWidget.CustomWidget,
    component,
    script: `/static/blog/${component}.js`,
    options,
  } satisfies WidgetConfig;
}

// A form value holder, like react-hook-form's field.
function Form({
  config,
  initial = "",
  onValue,
}: {
  config: WidgetConfig;
  initial?: unknown;
  onValue(value: unknown): void;
}) {
  const [value, setValue] = useState<unknown>(initial);

  return (
    <WidgetRenderer
      model={model}
      name="handle"
      value={value}
      widget={config}
      onChange={(next) => {
        setValue(next);
        onValue(next);
      }}
    />
  );
}

function Handle({
  value,
  onChange,
  options,
  error,
  setError,
  id,
}: {
  value: string | null;
  onChange(value: string): void;
  options: { prefix?: string };
  error: string | null;
  setError(message: string | null): void;
  id?: string;
}) {
  return (
    <div>
      <span>{options.prefix}</span>
      <input
        id={id}
        aria-label="handle"
        value={value ?? ""}
        onChange={(event) => {
          onChange(event.target.value);
          setError(event.target.value.includes(" ") ? "No spaces" : null);
        }}
      />
      {error && <p>{error}</p>}
    </div>
  );
}

beforeEach(() => {
  useAdminInfoMock.mockReturnValue({ data: { widgets: {}, formats: {} } });
});

afterEach(() => {
  resetCustomComponents();
  vi.restoreAllMocks();
});

describe("runtime", () => {
  it("puts every listed module and name on the window", () => {
    installRuntime();
    const modules = (
      window as unknown as Record<string, Record<string, unknown>>
    )[RUNTIME_GLOBAL];

    expect(Object.keys(modules)).toEqual(
      expect.arrayContaining([
        "react",
        "react/jsx-runtime",
        "react/jsx-dev-runtime",
        "react-dom",
        "@content-studio/admin",
        "@content-studio/ui",
      ]),
    );
    expect(Object.keys(adminModule).sort()).toEqual([...ADMIN_EXPORTS].sort());
    expect(Object.keys(uiModule).sort()).toEqual([...UI_EXPORTS].sort());

    for (const name of UI_EXPORTS) {
      expect(uiModule[name], name).toBeTruthy();
    }
    expect(typeof (modules.react as { useState: unknown }).useState).toBe(
      "function",
    );
  });
});

describe("CustomWidget", () => {
  it("renders the registered component with its options", () => {
    registerWidget("blog.Handle", Handle as never);
    const onValue = vi.fn();

    render(
      <Form
        config={widget("blog.Handle", { prefix: "@" })}
        onValue={onValue}
      />,
    );

    expect(screen.getByText("@")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("handle"), {
      target: { value: "demo" },
    });
    expect(onValue).toHaveBeenLastCalledWith("demo");
  });

  it("setError keeps the value from saving and gives it back", () => {
    registerWidget("blog.Handle", Handle as never);
    const onValue = vi.fn();

    render(<Form config={widget("blog.Handle")} onValue={onValue} />);
    const input = screen.getByLabelText("handle");

    fireEvent.change(input, { target: { value: "de mo" } });

    const reported = onValue.mock.lastCall?.[0];
    expect(reported).toBeInstanceOf(InvalidInput);
    expect(findInvalidInput(reported)?.message).toBe("No spaces");
    // The component still sees what the editor typed, and the error.
    expect(input).toHaveValue("de mo");
    expect(screen.getByText("No spaces")).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "demo" } });
    expect(onValue).toHaveBeenLastCalledWith("demo");
    expect(screen.queryByText("No spaces")).not.toBeInTheDocument();
  });

  it("loads the script on first use", async () => {
    const importer = vi.fn(async () => {
      registerWidget("blog.Lazy", Handle as never);
    });
    setScriptImporter(importer);

    render(<Form config={widget("blog.Lazy")} onValue={vi.fn()} />);

    expect(screen.getByTestId("custom-widget-loading")).toBeInTheDocument();
    expect(await screen.findByLabelText("handle")).toBeInTheDocument();
    expect(importer).toHaveBeenCalledWith("/static/blog/blog.Lazy.js");
  });

  it("falls back to the read-only value when the script registers nothing", async () => {
    setScriptImporter(async () => {});
    vi.spyOn(console, "error").mockImplementation(() => {});

    render(
      <Form config={widget("blog.Missing")} initial="kept" onValue={vi.fn()} />,
    );

    await waitFor(() =>
      expect(screen.getByRole("textbox")).toHaveAttribute("readonly"),
    );
    expect(screen.getByRole("textbox")).toHaveValue("kept");
    expect(reportMock).toHaveBeenCalledWith(
      expect.objectContaining({
        level: "error",
        title: 'Custom widget "blog.Missing" failed',
      }),
    );
  });

  it("falls back when the component throws", () => {
    registerWidget("blog.Broken", (() => {
      throw new Error("boom");
    }) as never);
    vi.spyOn(console, "error").mockImplementation(() => {});

    render(
      <Form config={widget("blog.Broken")} initial="kept" onValue={vi.fn()} />,
    );

    expect(screen.getByRole("textbox")).toHaveValue("kept");
  });

  it("uses the config a model field's widget class sends", () => {
    registerWidget("blog.Handle", Handle as never);
    const fieldModel = {
      label: "blog.article",
      fields: {
        handle: {
          type: FieldType.CharField,
          widget_class: FieldWidget.CustomWidget,
          widget: widget("blog.Handle", { prefix: "#" }),
        },
      },
    } as unknown as Model;

    render(
      <WidgetRenderer
        model={fieldModel}
        name="handle"
        value=""
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByText("#")).toBeInTheDocument();
  });
});

describe("CustomFormat", () => {
  const format = (component: string): FormatConfig => ({
    name: FieldFormat.CustomFormat,
    component,
    script: `/static/blog/${component}.js`,
    options: { max: 10 },
  });

  it("renders the registered component with its props", () => {
    registerFormat("blog.Bar", (({
      value,
      options,
      display,
    }: {
      value: number;
      options: { max: number };
      display: string;
    }) => (
      <span>
        {value} of {options.max} in a {display}
      </span>
    )) as never);

    render(
      <FormatRenderer
        value={4}
        field={{ type: FieldType.IntegerField }}
        format={format("blog.Bar")}
      />,
    );

    expect(screen.getByText("4 of 10 in a cell")).toBeInTheDocument();
  });

  it("loads once for every cell and shows text when it fails", async () => {
    const importer = vi.fn(() => Promise.reject(new Error("404")));
    setScriptImporter(importer);
    vi.spyOn(console, "error").mockImplementation(() => {});

    await act(async () => {
      render(
        <>
          <FormatRenderer value={1} format={format("blog.Gone")} />
          <FormatRenderer value={2} format={format("blog.Gone")} />
        </>,
      );
    });

    expect(await screen.findByText("1")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(importer).toHaveBeenCalledTimes(1);
  });
});
