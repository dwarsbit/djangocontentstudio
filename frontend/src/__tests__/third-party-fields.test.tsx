import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { CountryFormat } from "@/components/formats/country-format";
import { MoneyFormat } from "@/components/formats/number-format";
import { TagInput } from "@/components/ui/tag-input";
import { CountryWidget } from "@/components/widgets/country-widget";
import { MoneyWidget } from "@/components/widgets/money-widget";
import { TagWidget } from "@/components/widgets/tag-widget";
import { countryCodes, countryFlag } from "@/lib/countries";
import { moneyValue } from "@/lib/money";
import { FieldType, type Model, type ModelField } from "@/types";

const { httpMock } = vi.hoisted(() => ({ httpMock: { get: vi.fn() } }));

vi.mock("@/hooks/use-http", () => ({ useHttp: () => httpMock }));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: "en" },
  }),
}));

// cmdk scrolls the selected item into view, which jsdom lacks.
Element.prototype.scrollIntoView ??= () => {};

const MONEY: ModelField = {
  type: FieldType.MoneyField,
  verbose_name: "Price",
  required: false,
  currencies: [
    ["EUR", "Euro"],
    ["USD", "US Dollar"],
  ],
  default_currency: "EUR",
  decimal_places: 2,
} as ModelField;

const COUNTRY: ModelField = {
  type: FieldType.CountryField,
  verbose_name: "Origin",
  required: false,
  choices: [
    ["BE", "Belgium"],
    ["DE", "Germany"],
    ["NL", "Netherlands"],
    ["XK", "Kosovo"],
  ],
} as ModelField;

function Controlled<T>({
  initial,
  onChange,
  children,
}: {
  initial: T;
  onChange?: (value: T) => void;
  children: (value: T, setValue: (value: T) => void) => React.ReactNode;
}) {
  const [value, setValue] = useState(initial);

  return children(value, (next) => {
    setValue(next);
    onChange?.(next);
  });
}

describe("countries", () => {
  it("makes a flag of a two-letter code", () => {
    expect(countryFlag("NL")).toBe("🇳🇱");
    expect(countryFlag("nl")).toBe("🇳🇱");
    expect(countryFlag("EU1")).toBe("");
    expect(countryFlag("")).toBe("");
  });

  it("reads a value as codes", () => {
    expect(countryCodes("NL")).toEqual(["NL"]);
    expect(countryCodes(["NL", "", "BE"])).toEqual(["NL", "BE"]);
    expect(countryCodes("")).toEqual([]);
    expect(countryCodes(null)).toEqual([]);
  });
});

describe("moneyValue", () => {
  it("reads amounts and currencies", () => {
    expect(moneyValue({ amount: "1.50", currency: "EUR" })).toEqual({
      amount: "1.50",
      currency: "EUR",
    });
    expect(moneyValue({ amount: 2 })).toEqual({ amount: "2", currency: "" });
    expect(moneyValue(null)).toBeNull();
    expect(moneyValue("3")).toBeNull();
  });
});

describe("MoneyWidget", () => {
  it("types an amount in the default currency", async () => {
    const onChange = vi.fn();
    render(
      <Controlled<unknown> initial={null} onChange={onChange}>
        {(value, setValue) => (
          <MoneyWidget
            field={MONEY}
            value={value as never}
            onChange={setValue}
          />
        )}
      </Controlled>,
    );

    await userEvent.type(screen.getByRole("textbox"), "12.5");

    expect(onChange).toHaveBeenLastCalledWith({
      amount: "12.5",
      currency: "EUR",
    });
  });

  it("picks another currency", async () => {
    const onChange = vi.fn();
    render(
      <MoneyWidget
        field={MONEY}
        value={{ amount: "3", currency: "EUR" }}
        onChange={onChange}
      />,
    );

    await userEvent.click(screen.getByRole("button"));
    await userEvent.click(await screen.findByText("USD · US Dollar"));

    expect(onChange).toHaveBeenCalledWith({ amount: "3", currency: "USD" });
  });

  it("shows a single currency as a label", () => {
    render(
      <MoneyWidget
        field={{ ...MONEY, currencies: [["EUR", "Euro"]] }}
        value={null}
        onChange={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("EUR")).toBeTruthy();
  });

  it("clears an optional field with an empty amount", async () => {
    const onChange = vi.fn();
    render(
      <MoneyWidget
        field={MONEY}
        value={{ amount: "3", currency: "USD" }}
        onChange={onChange}
      />,
    );

    await userEvent.clear(screen.getByRole("textbox"));

    expect(onChange).toHaveBeenLastCalledWith(null);
  });
});

describe("CountryWidget", () => {
  it("picks a country from the list", async () => {
    const onChange = vi.fn();
    render(<CountryWidget field={COUNTRY} value="" onChange={onChange} />);

    await userEvent.click(screen.getByRole("button"));
    await userEvent.type(
      screen.getByPlaceholderText("widgets.country_widget.search"),
      "nether",
    );
    await userEvent.click(await screen.findByText("Netherlands"));

    expect(onChange).toHaveBeenCalledWith("NL");
  });

  it("shows the chosen country with its flag", () => {
    render(<CountryWidget field={COUNTRY} value="BE" onChange={vi.fn()} />);

    expect(screen.getByRole("button").textContent).toContain("🇧🇪 Belgium");
  });

  it("adds and removes countries of a multiple field", async () => {
    const onChange = vi.fn();
    render(
      <Controlled<string[]> initial={["NL"]} onChange={onChange}>
        {(value, setValue) => (
          <CountryWidget
            field={{ ...COUNTRY, multiple: true }}
            value={value}
            onChange={(next) => setValue(next as string[])}
          />
        )}
      </Controlled>,
    );

    await userEvent.click(
      screen.getByRole("button", { name: /widgets.country_widget.add/ }),
    );
    await userEvent.click(await screen.findByText("Germany"));
    expect(onChange).toHaveBeenLastCalledWith(["NL", "DE"]);

    await userEvent.click(screen.getByRole("button", { name: /Netherlands/ }));
    expect(onChange).toHaveBeenLastCalledWith(["DE"]);
  });
});

describe("TagInput suggestions", () => {
  it("adds a suggestion with the arrow keys and Enter", async () => {
    const onChange = vi.fn();
    render(
      <TagInput
        value={["home"]}
        onChange={onChange}
        suggestions={["home", "office", "wood"]}
      />,
    );

    const input = screen.getByRole("combobox");
    await userEvent.click(input);

    // Tags already added are not suggested.
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "office",
      "wood",
    ]);

    await userEvent.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(onChange).toHaveBeenCalledWith(["home", "wood"]);
  });

  it("adds a clicked suggestion", async () => {
    const onChange = vi.fn();
    render(
      <TagInput value={[]} onChange={onChange} suggestions={["office"]} />,
    );

    await userEvent.click(screen.getByRole("combobox"));
    fireEvent.click(screen.getByRole("option"));

    expect(onChange).toHaveBeenCalledWith(["office"]);
  });

  it("keeps the typed text with Enter when nothing is highlighted", async () => {
    const onChange = vi.fn();
    render(
      <TagInput value={[]} onChange={onChange} suggestions={["office"]} />,
    );

    await userEvent.type(screen.getByRole("combobox"), "off{Enter}");

    expect(onChange).toHaveBeenCalledWith(["off"]);
  });
});

describe("TagWidget", () => {
  const model = { label: "testapp.offer" } as Model;

  function renderWidget(options?: { suggestions?: boolean }) {
    const client = new QueryClient();
    return render(
      <QueryClientProvider client={client}>
        <TagWidget
          field={{ type: FieldType.TaggableManager } as ModelField}
          value={[]}
          onChange={vi.fn()}
          model={model}
          name="tags"
          options={options}
        />
      </QueryClientProvider>,
    );
  }

  it("asks for suggestions with the option", async () => {
    httpMock.get.mockResolvedValue({ data: { tags: ["office", "home"] } });
    renderWidget({ suggestions: true });

    await userEvent.click(screen.getByRole("combobox"));

    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2));
    expect(httpMock.get).toHaveBeenCalledWith(
      "/content/testapp.offer/tags/tags",
      { params: {} },
    );
  });

  it("asks for nothing without it", () => {
    httpMock.get.mockClear();
    renderWidget();

    expect(screen.queryByRole("combobox")).toBeNull();
    expect(httpMock.get).not.toHaveBeenCalled();
  });
});

describe("MoneyFormat", () => {
  it("shows the amount in its own currency", () => {
    const { container } = render(
      <MoneyFormat value={{ amount: "1250.00", currency: "USD" }} />,
    );

    expect(container.textContent).toBe("$1,250.00");
  });

  it("shows nothing without a value", () => {
    const { container } = render(<MoneyFormat value={null} emptyValue="-" />);

    expect(container.textContent).toBe("-");
  });
});

describe("CountryFormat", () => {
  it("shows the flag and name", () => {
    const { container } = render(<CountryFormat value="NL" field={COUNTRY} />);

    expect(container.textContent).toBe("🇳🇱Netherlands");
  });

  it("shows the flag and code, with the name on hover", () => {
    render(
      <CountryFormat value="NL" field={COUNTRY} options={{ show: "code" }} />,
    );

    expect(screen.getByTitle("Netherlands").textContent).toBe("🇳🇱NL");
  });

  it("shows only the flag", () => {
    render(
      <CountryFormat value="NL" field={COUNTRY} options={{ show: "flag" }} />,
    );

    expect(screen.getByTitle("Netherlands").textContent).toBe("🇳🇱Netherlands");
  });

  it("shows three countries, then the number of others", () => {
    const { container } = render(
      <CountryFormat value={["BE", "DE", "NL", "XK"]} field={COUNTRY} />,
    );

    expect(container.textContent).toContain("Netherlands");
    expect(container.textContent).not.toContain("Kosovo");
    expect(screen.getByTitle("Kosovo")).toBeTruthy();
  });
});
