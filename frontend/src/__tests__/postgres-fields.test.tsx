import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { KeyValueFormat } from "@/components/formats/key-value-format";
import { RangeFormat } from "@/components/formats/range-format";
import { ListWidget } from "@/components/widgets/list-widget";
import { RangeWidget } from "@/components/widgets/range-widget";
import { InvalidInput } from "@/lib/invalid-input";
import { boxesToRange, rangeBoxes } from "@/lib/ranges";
import { FieldType, type ModelField } from "@/types";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: "en" },
  }),
}));

/** A widget wired to state, as the form wires it. */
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

const messages = { order: "order", orderExclusive: "order exclusive" };

const integerRange = {
  type: FieldType.IntegerRangeField,
  verbose_name: "Ages",
  range_kind: "integer",
} as ModelField;

const decimalRange = {
  type: FieldType.DecimalRangeField,
  verbose_name: "Prices",
  range_kind: "decimal",
} as ModelField;

describe("ranges", () => {
  it("turns the boxes into a range, with open ends", () => {
    expect(
      boxesToRange({ lower: "1", upper: "5" }, "integer", messages),
    ).toEqual({ lower: 1, upper: 5 });
    expect(
      boxesToRange({ lower: "18", upper: " " }, "integer", messages),
    ).toEqual({ lower: 18, upper: null });
    expect(boxesToRange({ lower: "", upper: "" }, "integer", messages)).toBe(
      null,
    );
    // Decimals stay text, as the server sends them.
    expect(
      boxesToRange({ lower: "1.50", upper: "10" }, "decimal", messages),
    ).toEqual({ lower: "1.50", upper: "10" });
  });

  it("refuses a start after the end", () => {
    expect(
      boxesToRange({ lower: "5", upper: "1" }, "integer", messages),
    ).toMatchObject({ message: "order" });
    // An integer range of one number is fine; a decimal one is empty.
    expect(
      boxesToRange({ lower: "3", upper: "3" }, "integer", messages),
    ).toEqual({ lower: 3, upper: 3 });
    expect(
      boxesToRange({ lower: "3", upper: "3" }, "decimal", messages),
    ).toMatchObject({ message: "order exclusive" });
  });

  it("compares datetimes as instants", () => {
    expect(
      boxesToRange(
        { lower: "2026-12-03T17:00:00+01:00", upper: "2026-12-03T09:00:00Z" },
        "datetime",
        messages,
      ),
    ).toMatchObject({ message: "order exclusive" });
    expect(
      boxesToRange(
        { lower: "2026-12-03T09:00:00Z", upper: "2026-12-03T17:00:00Z" },
        "datetime",
        messages,
      ),
    ).toEqual({
      lower: "2026-12-03T09:00:00Z",
      upper: "2026-12-03T17:00:00Z",
    });
  });

  it("shows what was typed again for an invalid range", () => {
    const invalid = boxesToRange(
      { lower: "5", upper: "1" },
      "integer",
      messages,
    ) as InvalidInput;

    expect(rangeBoxes(invalid)).toEqual({ lower: "5", upper: "1" });
    expect(rangeBoxes({ lower: 1, upper: null })).toEqual({
      lower: "1",
      upper: "",
    });
    expect(rangeBoxes(null)).toEqual({ lower: "", upper: "" });
  });
});

describe("RangeWidget", () => {
  it("edits the two ends", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <Controlled
        initial={{ lower: 1, upper: 5 } as unknown}
        onChange={onChange}
      >
        {(value, setValue) => (
          <RangeWidget field={integerRange} value={value} onChange={setValue} />
        )}
      </Controlled>,
    );

    const upper = screen.getByRole("spinbutton", { name: /upper_label/ });
    expect(upper).toHaveValue(5);

    await user.clear(upper);
    expect(onChange).toHaveBeenLastCalledWith({ lower: 1, upper: null });

    await user.type(upper, "9");
    expect(onChange).toHaveBeenLastCalledWith({ lower: 1, upper: 9 });

    await user.clear(screen.getByRole("spinbutton", { name: /lower_label/ }));
    await user.clear(upper);
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it("keeps a start after the end from saving", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <Controlled initial={null as unknown} onChange={onChange}>
        {(value, setValue) => (
          <RangeWidget field={integerRange} value={value} onChange={setValue} />
        )}
      </Controlled>,
    );

    await user.type(
      screen.getByRole("spinbutton", { name: /lower_label/ }),
      "7",
    );
    await user.type(
      screen.getByRole("spinbutton", { name: /upper_label/ }),
      "2",
    );

    const last = onChange.mock.lastCall?.[0];
    expect(last).toBeInstanceOf(InvalidInput);
    expect(last.message).toBe("widgets.range_widget.order");
    // The boxes keep what was typed.
    expect(screen.getByRole("spinbutton", { name: /upper_label/ })).toHaveValue(
      2,
    );
  });

  it("says a decimal range's end is not in it", () => {
    render(
      <RangeWidget
        field={decimalRange}
        value={{ lower: "1.5", upper: "10" }}
        onChange={vi.fn()}
      />,
    );

    expect(
      screen.getByText("widgets.range_widget.exclusive_hint"),
    ).toBeInTheDocument();
  });
});

describe("RangeFormat", () => {
  it("shows both ends, or the open one", () => {
    const { rerender } = render(
      <RangeFormat value={{ lower: 1, upper: 5 }} field={integerRange} />,
    );
    expect(screen.getByText("1–5")).toBeInTheDocument();

    rerender(
      <RangeFormat value={{ lower: 18, upper: null }} field={integerRange} />,
    );
    expect(
      screen.getByText('formats.range.at_least {"value":"18"}'),
    ).toBeInTheDocument();

    rerender(
      <RangeFormat value={{ lower: null, upper: 9 }} field={integerRange} />,
    );
    expect(
      screen.getByText('formats.range.at_most {"value":"9"}'),
    ).toBeInTheDocument();

    rerender(
      <RangeFormat value={{ lower: null, upper: "10" }} field={decimalRange} />,
    );
    expect(
      screen.getByText('formats.range.below {"value":"10"}'),
    ).toBeInTheDocument();
  });

  it("shows the empty value for no range", () => {
    render(<RangeFormat value={null} field={integerRange} emptyValue="—" />);
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});

describe("KeyValueFormat", () => {
  it("shows pairs as pills", () => {
    render(<KeyValueFormat value={{ color: "red", size: "", wifi: null }} />);

    expect(screen.getByText("color: red")).toBeInTheDocument();
    expect(screen.getByText("size")).toBeInTheDocument();
    expect(screen.getByText("wifi")).toBeInTheDocument();
  });
});

describe("ListWidget for an ArrayField", () => {
  it("takes numbers for an integer base field", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const field = {
      type: FieldType.ArrayField,
      base_field: { type: "IntegerField" },
    } as ModelField;
    render(
      <Controlled initial={[1, 2] as unknown} onChange={onChange}>
        {(value, setValue) => (
          <ListWidget field={field} value={value} onChange={setValue} />
        )}
      </Controlled>,
    );

    const second = screen.getByRole("spinbutton", { name: /item.*2/ });
    await user.clear(second);
    await user.type(second, "7");

    expect(onChange).toHaveBeenLastCalledWith([1, 7]);
  });

  it("stops adding rows at the size", () => {
    const field = {
      type: FieldType.ArrayField,
      base_field: { type: "CharField" },
      size: 2,
    } as ModelField;
    const { rerender } = render(
      <ListWidget field={field} value={["a"]} onChange={vi.fn()} />,
    );

    expect(
      screen.getByRole("button", { name: /list_widget.add/ }),
    ).toBeInTheDocument();

    rerender(
      <ListWidget field={field} value={["a", "b"]} onChange={vi.fn()} />,
    );
    expect(
      screen.queryByRole("button", { name: /list_widget.add/ }),
    ).not.toBeInTheDocument();
  });
});
