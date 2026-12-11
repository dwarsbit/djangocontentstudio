import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
      },
    },
  }),
}));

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
  httpMock.post.mockResolvedValue({ data: { [name]: resolved } });
  const onChange = vi.fn();

  function Harness() {
    const form = useForm<FieldValues>({ defaultValues: { id: 3, project: 1 } });

    return (
      <QueryClientProvider client={new QueryClient()}>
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
});
