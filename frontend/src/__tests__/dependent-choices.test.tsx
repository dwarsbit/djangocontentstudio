import { act, render, screen, waitFor } from "@testing-library/react";
import { useContext, useEffect } from "react";
import {
  type FieldValues,
  useController,
  useForm,
  type UseFormReturn,
} from "react-hook-form";
import { describe, expect, it, vi } from "vitest";

import { DependentChoices } from "@/components/content-editor/dependent-choices";
import { Form } from "@/components/ui/form";
import {
  allowedChoices,
  choiceKey,
  DependentPickerContext,
  type LimitChoicesTo,
  missingFields,
} from "@/lib/dependent-choices";
import type { Model } from "@/types";

const httpMock = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("@/hooks/use-http", () => ({
  useHttp: () => httpMock,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: "en" },
  }),
}));

const MODEL = {
  label: "testapp.trip",
  fields: {
    land: { type: "CharField", verbose_name: "land" },
    country: { type: "ForeignKey", verbose_name: "country" },
    city: { type: "ForeignKey", verbose_name: "city" },
    stops: { type: "ManyToManyField", verbose_name: "stops" },
    region: {
      type: "CharField",
      verbose_name: "region",
      choices: [
        ["noord-holland", "Noord-Holland"],
        ["zuid-holland", "Zuid-Holland"],
        ["vlaanderen", "Vlaanderen"],
      ],
    },
  },
} as unknown as Model;

const REGIONS: LimitChoicesTo = {
  fields: ["land"],
  choices: { nl: ["noord-holland", "zuid-holland"], be: ["vlaanderen"] },
};
const CITIES: LimitChoicesTo = {
  fields: ["country"],
  prefill: { country: "country" },
};

describe("dependent choices helpers", () => {
  it("compares values as text", () => {
    expect(choiceKey({ id: 3 })).toBe("3");
    expect(choiceKey(true)).toBe("true");
    expect(choiceKey(null)).toBe("");
  });

  it("allows the choices of the other field's value", () => {
    expect([...allowedChoices(REGIONS, { land: "nl" })!]).toEqual([
      "noord-holland",
      "zuid-holland",
    ]);
    expect([...allowedChoices(REGIONS, { land: "de" })!]).toEqual([]);
    expect(allowedChoices(CITIES, { country: 1 })).toBeNull();
  });

  it("names the empty fields a limit reads", () => {
    expect(missingFields(CITIES, { country: null })).toEqual(["country"]);
    expect(missingFields(CITIES, { country: [] })).toEqual(["country"]);
    expect(missingFields(CITIES, { country: 1 })).toEqual([]);
  });
});

function Picker({ model, name }: { model: Model; name: string }) {
  const picker = useContext(DependentPickerContext);

  return (
    <div>
      <ul data-testid="choices">
        {model.fields[name].choices?.map(([value, label]) => (
          <li key={value}>{label}</li>
        ))}
      </ul>
      <pre data-testid="picker">{JSON.stringify(picker)}</pre>
    </div>
  );
}

function Harness({
  name,
  limit,
  defaults,
  formRef,
}: {
  name: string;
  limit: LimitChoicesTo;
  defaults: FieldValues;
  formRef: { current: UseFormReturn | null };
}) {
  const form = useForm<FieldValues>({ defaultValues: defaults });

  useEffect(() => {
    formRef.current = form;
  }, [form, formRef]);

  return (
    <Form {...form}>
      <Field name={name} limit={limit} />
    </Form>
  );
}

function Field({ name, limit }: { name: string; limit: LimitChoicesTo }) {
  const { field } = useController({ name });

  return (
    <DependentChoices
      limit={limit}
      model={MODEL}
      name={name}
      value={field.value}
      onChange={field.onChange}
      labelOf={(other) => other.toUpperCase()}
    >
      {(model) => <Picker model={model} name={name} />}
    </DependentChoices>
  );
}

function setup(name: string, limit: LimitChoicesTo, defaults: FieldValues) {
  const formRef: { current: UseFormReturn | null } = { current: null };

  render(
    <Harness name={name} limit={limit} defaults={defaults} formRef={formRef} />,
  );

  return formRef;
}

describe("DependentChoices", () => {
  it("waits while the value it reads is empty", () => {
    setup("city", CITIES, { country: null, city: null });

    expect(screen.getByRole("note")).toHaveTextContent(
      'dependent_choices.choose_first {"field":"COUNTRY"}',
    );
    // The widget shows, disabled.
    expect(screen.getByTestId("picker").closest("[inert]")).not.toBeNull();
  });

  it("gives relation pickers the values it reads and the prefill", () => {
    const country = { id: 1, __str__: "Netherlands" };

    setup("city", CITIES, { country, city: null });

    expect(JSON.parse(screen.getByTestId("picker").textContent!)).toEqual({
      depends: { country: 1 },
      relationsPath: "/content/testapp.trip",
      prefill: { country },
    });
  });

  it("offers the choices of the other field's value", async () => {
    const form = setup("region", REGIONS, { land: "nl", region: "" });

    expect(screen.getByTestId("choices")).toHaveTextContent(
      "Noord-HollandZuid-Holland",
    );

    act(() => form.current!.setValue("land", "be"));

    await waitFor(() =>
      expect(screen.getByTestId("choices")).toHaveTextContent("Vlaanderen"),
    );
  });

  it("clears a choice that no longer fits, with a note", async () => {
    const form = setup("region", REGIONS, {
      land: "nl",
      region: "zuid-holland",
    });

    act(() => form.current!.setValue("land", "be"));

    await waitFor(() => expect(form.current!.getValues("region")).toBe(""));
    expect(screen.getByRole("status")).toHaveTextContent(
      '"items":"Zuid-Holland"',
    );
  });

  it("keeps a loaded value until a value it reads changes", () => {
    const form = setup("region", REGIONS, {
      land: "be",
      region: "zuid-holland",
    });

    expect(form.current!.getValues("region")).toBe("zuid-holland");
    expect(screen.getByTestId("choices")).toHaveTextContent(
      "Zuid-HollandVlaanderen",
    );
  });

  it("asks the server whether a chosen object still fits", async () => {
    httpMock.post.mockResolvedValueOnce({ data: [] });
    const form = setup("city", CITIES, {
      country: { id: 1, __str__: "Netherlands" },
      city: { id: 7, __str__: "Utrecht" },
    });

    act(() => form.current!.setValue("country", { id: 2, __str__: "Belgium" }));

    await waitFor(() => expect(form.current!.getValues("city")).toBeNull());
    expect(httpMock.post).toHaveBeenCalledWith(
      "/content/testapp.trip/relations/city",
      { search: "", depends: { country: 2 }, pk: 7 },
    );
    expect(screen.getByRole("status")).toHaveTextContent('"items":"Utrecht"');
  });

  it("removes only the chosen objects that no longer fit", async () => {
    httpMock.post.mockResolvedValueOnce({
      data: [{ id: 8, __str__: "Rotterdam" }],
    });
    const form = setup("stops", CITIES, {
      country: { id: 1, __str__: "Netherlands" },
      stops: [
        { id: 7, __str__: "Ghent" },
        { id: 8, __str__: "Rotterdam" },
      ],
    });

    act(() => form.current!.setValue("country", { id: 3, __str__: "Europe" }));

    await waitFor(() =>
      expect(form.current!.getValues("stops")).toEqual([
        { id: 8, __str__: "Rotterdam" },
      ]),
    );
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/content/testapp.trip/relations/stops",
      { search: "", depends: { country: 3 }, pks: [7, 8] },
    );
  });

  it("clears a chosen object once the value it reads is emptied", async () => {
    httpMock.post.mockClear();
    const form = setup("city", CITIES, {
      country: { id: 1, __str__: "Netherlands" },
      city: { id: 7, __str__: "Utrecht" },
    });

    act(() => form.current!.setValue("country", null));

    await waitFor(() => expect(form.current!.getValues("city")).toBeNull());
    expect(httpMock.post).not.toHaveBeenCalled();
    expect(screen.getByRole("note")).toBeInTheDocument();
  });
});
