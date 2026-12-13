import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { type FieldValues, useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";

import { ResourcePathContext } from "@/components/content-editor/resource-path";
import { FallbackValue } from "@/components/formats/fallback-value";
import { Form } from "@/components/ui/form";
import { ForeignKeyWidget } from "@/components/widgets/foreign-key-widget";
import type { FallbackConfig, FallbackValue as IFallbackValue } from "@/types";
import type { Model, Resource } from "@/types";

const httpMock = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("@/hooks/use-http", () => ({
  useHttp: () => httpMock,
}));

// cmdk scrolls its selected item into view; jsdom has no layout.
Element.prototype.scrollIntoView = vi.fn();

const MAYA: IFallbackValue = {
  value: { id: "7", __str__: "Maya Lindqvist", initials: "ML" },
  source: "Project lead",
};

function modelWith(fallback: FallbackConfig): Model {
  return {
    label: "testapp.task",
    verbose_name: "task",
    verbose_name_plural: "tasks",
    tenant_field: null,
    admin: {
      is_singleton: false,
      icon: null,
      fallbacks: { assignee: fallback },
      list: {
        per_page: 20,
        description: "",
        display: [],
        search: false,
        filter: [],
        sortable_by: null,
        actions: [],
      },
      edit: { main: [], sidebar: [], inlines: [] },
      permissions: {
        add_permission: true,
        change_permission: true,
        delete_permission: true,
        view_permission: true,
      },
    },
    fields: {},
  };
}

const RULE: FallbackConfig = {
  label: "Project lead",
  source: "Project lead",
  on_save: false,
  fields: ["project"],
};

function Harness({
  model,
  value,
  onChange,
}: {
  model: Model;
  value: Resource | null;
  onChange: (value: unknown) => void;
}) {
  const form = useForm<FieldValues>({
    defaultValues: { id: 3, project: { id: 1, __str__: "Website relaunch" } },
  });

  const [queryClient] = useState(() => new QueryClient());

  return (
    <QueryClientProvider client={queryClient}>
      <ResourcePathContext value="/content/testapp.task">
        <Form {...form}>
          <ForeignKeyWidget
            name="assignee"
            model={model}
            value={value}
            onChange={onChange}
          />
        </Form>
      </ResourcePathContext>
    </QueryClientProvider>
  );
}

function setup({
  config = RULE,
  value = null,
  resolved = MAYA,
}: {
  config?: FallbackConfig;
  value?: Resource | null;
  resolved?: IFallbackValue | null;
} = {}) {
  httpMock.post.mockReset();
  httpMock.post.mockImplementation((url: string) =>
    Promise.resolve({
      data: url.endsWith("/fallbacks")
        ? { assignee: resolved }
        : [{ id: "9", __str__: "Jonas Weber" }],
    }),
  );
  const onChange = vi.fn();
  render(
    <Harness model={modelWith(config)} value={value} onChange={onChange} />,
  );
  return { onChange };
}

describe("fallback values in the relation picker", () => {
  it("asks for the fallback with the form's values", async () => {
    setup();

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/content/testapp.task/fallbacks",
        { values: { project: 1 }, id: 3, fields: ["assignee"] },
      ),
    );
  });

  it("shows an empty field's fallback greyed out, with its badge", async () => {
    setup();

    const ghost = await screen.findByText("Maya Lindqvist");
    const shown = ghost.closest("[data-slot=fallback-value]");

    expect(shown).toHaveClass("text-muted-foreground");
    expect(shown).toHaveTextContent("Project lead");
  });

  it("shows no badge without a label", async () => {
    setup({ config: { ...RULE, label: null } });

    const ghost = await screen.findByText("Maya Lindqvist");

    expect(ghost.closest("[data-slot=fallback-value]")).not.toHaveTextContent(
      "Project lead",
    );
  });

  it("shows no badge for a value copied on save", async () => {
    setup({ config: { ...RULE, on_save: true } });

    const ghost = await screen.findByText("Maya Lindqvist");

    expect(ghost.closest("[data-slot=fallback-value]")).not.toHaveTextContent(
      "Project lead",
    );
  });

  it("offers the fallback first in the picker, which empties the field", async () => {
    const { onChange } = setup({ value: { id: "9", __str__: "Jonas Weber" } });

    await userEvent.click(screen.getByText("Jonas Weber"));
    const option = await screen.findByText("fallbacks.heading");
    expect(option).toBeInTheDocument();

    await userEvent.click(screen.getByText("Maya Lindqvist"));

    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("brings a rule back with the reset button", async () => {
    const { onChange } = setup({ value: { id: "9", __str__: "Jonas Weber" } });

    await userEvent.click(
      await screen.findByRole("button", { name: "fallbacks.reset" }),
    );

    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("has no reset button for a value copied on save", async () => {
    setup({
      config: { ...RULE, on_save: true },
      value: { id: "9", __str__: "Jonas Weber" },
    });

    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());

    expect(
      screen.queryByRole("button", { name: "fallbacks.reset" }),
    ).not.toBeInTheDocument();
  });

  it("shows nothing when the fallback leads nowhere", async () => {
    setup({ resolved: null });

    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());

    expect(screen.queryByText("Maya Lindqvist")).not.toBeInTheDocument();
  });
});

describe("FallbackValue", () => {
  it("shows the value greyed out with where it comes from", () => {
    httpMock.post.mockReset();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FallbackValue fallback={MAYA} />
      </QueryClientProvider>,
    );

    const shown = screen
      .getByText("Maya Lindqvist")
      .closest("[data-slot=fallback-value]");

    expect(shown).toHaveClass("text-muted-foreground");
    expect(shown).toHaveTextContent("fallbacks.from");
  });
});
