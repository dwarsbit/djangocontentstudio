import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { type FieldValues, useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";

import { ResourcePathContext } from "@/components/content-editor/resource-path";
import { Form } from "@/components/ui/form";
import { WidgetRenderer } from "@/components/widgets/renderer";
import type { FallbackConfig, FallbackValue, Model } from "@/types";
import { FieldType, FieldWidget } from "@/types";

const httpMock = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("@/hooks/use-http", () => ({
  useHttp: () => httpMock,
}));

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: () => ({
    data: {
      widgets: {
        [FieldType.CharField]: { name: FieldWidget.InputWidget },
        [FieldType.BooleanField]: { name: FieldWidget.CheckboxWidget },
        [FieldType.ManyToManyField]: { name: FieldWidget.ManyToManyWidget },
      },
    },
  }),
}));

vi.mock("@/hooks/use-discover", () => ({
  useDiscover: () => ({ data: undefined }),
}));

// cmdk scrolls its selected item into view; jsdom has no layout.
Element.prototype.scrollIntoView = vi.fn();

const RULE: FallbackConfig = {
  label: "Project",
  source: "Project",
  on_save: false,
  fields: ["project"],
  empty: "",
};

function modelWith(fallbacks: Record<string, FallbackConfig>): Model {
  return {
    label: "testapp.task",
    verbose_name: "task",
    verbose_name_plural: "tasks",
    tenant_field: null,
    admin: { fallbacks },
    fields: {
      seo_title: { type: FieldType.CharField, max_length: 60 },
      priority: {
        type: FieldType.CharField,
        choices: [
          ["normal", "Normal"],
          ["high", "High"],
        ],
      },
      billable: { type: FieldType.BooleanField },
      watchers: {
        type: FieldType.ManyToManyField,
        related_model: "auth.user",
      },
    },
  } as unknown as Model;
}

function setup(
  name: string,
  value: unknown,
  resolved: FallbackValue | null,
  config: FallbackConfig = RULE,
) {
  httpMock.post.mockReset();
  httpMock.post.mockImplementation((url: string) =>
    Promise.resolve({
      data: url.endsWith("/fallbacks")
        ? { [name]: resolved }
        : [{ id: "9", __str__: "Jonas Weber" }],
    }),
  );
  const onChange = vi.fn();

  function Harness() {
    const form = useForm<FieldValues>({ defaultValues: { id: 3, project: 1 } });

    const [queryClient] = useState(() => new QueryClient());

    return (
      <QueryClientProvider client={queryClient}>
        <ResourcePathContext value="/content/testapp.task">
          <Form {...form}>
            <WidgetRenderer
              model={modelWith({ [name]: config })}
              name={name}
              value={value}
              onChange={onChange}
            />
          </Form>
        </ResourcePathContext>
      </QueryClientProvider>
    );
  }

  render(<Harness />);
  return { onChange };
}

describe("fallback values of other fields", () => {
  it("shows a text field's fallback as its placeholder, with the badge", async () => {
    setup("seo_title", "", { value: "Launch day", source: "Project" });

    expect(
      await screen.findByPlaceholderText("Launch day"),
    ).toBeInTheDocument();
    expect(screen.getByText("Project")).toBeInTheDocument();
  });

  it("shows a choice's fallback greyed out in the widget", async () => {
    setup("priority", "", { value: "high", source: "Project" });

    const ghost = await screen.findByText("High");

    expect(ghost.closest("[data-slot=fallback-value]")).not.toBeNull();
  });

  it("shows no badge for a value copied on save", async () => {
    setup(
      "seo_title",
      "",
      { value: "Launch day", source: "Project" },
      { ...RULE, on_save: true },
    );

    await screen.findByPlaceholderText("Launch day");

    expect(screen.queryByText("Project")).toBeNull();
  });

  it("goes back to a rule with the reset button", async () => {
    const { onChange } = setup("priority", "normal", {
      value: "high",
      source: "Project",
    });

    await userEvent.click(
      await screen.findByRole("button", { name: "fallbacks.reset_value" }),
    );

    expect(onChange).toHaveBeenCalledWith("");
  });

  it("has no reset button for text, which the editor clears", async () => {
    setup("seo_title", "Own title", { value: "Launch day", source: "Project" });

    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());

    expect(
      screen.queryByRole("button", { name: "fallbacks.reset_value" }),
    ).toBeNull();
  });

  it("keeps a greyed-out select as wide as a filled one", async () => {
    setup("priority", "", { value: "high", source: "Project" });

    const ghost = (await screen.findByText("High")).closest(
      "[data-slot=fallback-value]",
    );

    // Columns stretch the select's trigger, as the form's own column does.
    expect(ghost).toHaveClass("flex", "flex-col");
    expect(ghost?.firstElementChild).toHaveClass("flex", "flex-col");
  });

  it("offers nothing to remove from greyed-out items", async () => {
    setup("watchers", [], {
      value: [{ id: "7", __str__: "Maya Lindqvist" }],
      source: "Project",
    });

    await screen.findByText("Maya Lindqvist");

    expect(
      screen.queryByRole("button", { name: /relation_widget.remove/ }),
    ).toBeNull();
  });

  it("replaces greyed-out items with what the editor picks", async () => {
    const { onChange } = setup("watchers", [], {
      value: [{ id: "7", __str__: "Maya Lindqvist" }],
      source: "Project",
    });

    await userEvent.click(await screen.findByText("Maya Lindqvist"));
    await userEvent.click(await screen.findByText("Jonas Weber"));

    expect(onChange).toHaveBeenCalledWith([
      { id: "9", __str__: "Jonas Weber" },
    ]);
  });
});
