import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DateRangeFilter } from "@/components/filters/date-range-filter";
import { FormatRenderer } from "@/components/formats/renderer";
import { Form } from "@/components/ui/form";
import { DateRangeWidget } from "@/components/widgets/date-range-widget";
import {
  formatDateRange,
  matchPreset,
  presetRange,
  rangeLength,
  toRangeValue,
  withRangeEnd,
} from "@/lib/date-range";
import { FieldFormat, FieldType, type Model, type ModelField } from "@/types";

const useAdminInfoMock = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: useAdminInfoMock,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { date?: string; count?: number }) =>
      options?.date !== undefined
        ? `${key}:${options.date}`
        : options?.count !== undefined
          ? `${key}:${options.count}`
          : key,
    i18n: { language: "en" },
  }),
}));

beforeEach(() => {
  useAdminInfoMock.mockReturnValue({ data: { formats: {}, widgets: {} } });
  vi.useFakeTimers({ toFake: ["Date"] });
  // Sunday, November 29, 2026.
  vi.setSystemTime(new Date(2026, 10, 29, 12));
});

afterEach(() => {
  vi.useRealTimers();
});

const day = (month: number, date: number, year = 2026) =>
  new Date(year, month - 1, date);
const iso = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

const START: ModelField = {
  type: FieldType.DateField,
  verbose_name: "dates",
  required: false,
} as ModelField;

const MODEL = {
  fields: {
    starts_on: START,
    ends_on: { ...START, verbose_name: "ends on" },
  },
} as unknown as Model;

function dayButton(name: RegExp) {
  return screen.getAllByRole("button", { name })[0];
}

describe("date-range", () => {
  it("picks the days of the presets", () => {
    const today = day(11, 29);
    const range = (preset: Parameters<typeof presetRange>[0], start = 0) => {
      const { from, to } = presetRange(preset, today, start);
      return [iso(from), iso(to)];
    };

    expect(range("today")).toEqual(["2026-11-29", "2026-11-29"]);
    expect(range("tomorrow")).toEqual(["2026-11-30", "2026-11-30"]);
    expect(range("last_7_days")).toEqual(["2026-11-23", "2026-11-29"]);
    expect(range("next_30_days")).toEqual(["2026-11-29", "2026-12-28"]);
    expect(range("this_month")).toEqual(["2026-11-01", "2026-11-30"]);
    expect(range("last_month")).toEqual(["2026-10-01", "2026-10-31"]);
    expect(range("next_month")).toEqual(["2026-12-01", "2026-12-31"]);
    expect(range("this_year")).toEqual(["2026-01-01", "2026-12-31"]);
    // Weeks start on the language's first day: Sunday, or Monday.
    expect(range("this_week")).toEqual(["2026-11-29", "2026-12-05"]);
    expect(range("this_week", 1)).toEqual(["2026-11-23", "2026-11-29"]);
    expect(range("next_week", 1)).toEqual(["2026-11-30", "2026-12-06"]);
    expect(range("last_week", 1)).toEqual(["2026-11-16", "2026-11-22"]);
  });

  it("knows the preset of a range", () => {
    const today = day(11, 29);

    expect(
      matchPreset(["today", "this_month"], day(11, 1), day(11, 30), today),
    ).toBe("this_month");
    expect(matchPreset(["today"], day(11, 1), day(11, 30), today)).toBeNull();
  });

  it("writes the shared month and year once", () => {
    // Intl puts thin spaces around the dash.
    const plain = (range: ReturnType<typeof formatDateRange>) =>
      range && { ...range, text: range.text.replace(/[\u2009\u202f]/g, " ") };
    const text = (from?: Date, to?: Date, style?: "short" | "long") =>
      plain(formatDateRange(from, to, { style, locale: "en-US" }));

    expect(text(day(12, 3), day(12, 9))?.text).toBe("Dec 3 – 9, 2026");
    expect(text(day(11, 28), day(12, 2))?.text).toBe("Nov 28 – Dec 2, 2026");
    expect(text(day(12, 31), day(1, 1, 2027))?.text).toBe(
      "Dec 31, 2026 – Jan 1, 2027",
    );
    expect(text(day(12, 3), day(12, 3))?.text).toBe("Dec 3, 2026");
    expect(text(day(12, 3), day(12, 9), "short")?.text).toBe("Dec 3 – 9");
    expect(text(day(12, 3), day(12, 9), "long")?.text).toBe(
      "December 3 – 9, 2026",
    );
    expect(text(day(12, 3))).toEqual({ text: "Dec 3, 2026", open: "end" });
    expect(text(undefined, day(12, 9))).toEqual({
      text: "Dec 9, 2026",
      open: "start",
    });
    expect(text()).toBeNull();
    expect(
      plain(formatDateRange(day(12, 3), day(12, 9), { locale: "nl" }))?.text,
    ).toBe("3–9 dec 2026");
  });

  it("counts both ends", () => {
    expect(rangeLength(day(12, 3), day(12, 9))).toBe(7);
    expect(rangeLength(day(12, 3), day(12, 3))).toBe(1);
    // Across the end of summer time.
    expect(rangeLength(day(10, 20), day(11, 2))).toBe(14);
  });

  it("reads range values and puts two fields together", () => {
    expect(toRangeValue({ lower: "2026-12-03", upper: null })).toEqual({
      lower: "2026-12-03",
      upper: null,
    });
    expect(toRangeValue({ lower: null, upper: null })).toBeNull();
    expect(toRangeValue("2026-12-03")).toBeNull();

    const format = {
      name: FieldFormat.DateRangeFormat,
      options: { end_field: "ends_on" },
    };
    expect(
      withRangeEnd(format, "2026-12-03", { ends_on: "2026-12-09" }),
    ).toEqual({ lower: "2026-12-03", upper: "2026-12-09" });
    expect(withRangeEnd({ name: FieldFormat.DateFormat }, "x", {})).toBe("x");
  });
});

function TwoFields({
  defaults,
  onValues,
  presets = ["today", "this_week", "next_month"],
}: {
  defaults: Record<string, string | null>;
  onValues(values: Record<string, unknown>): void;
  presets?: string[];
}) {
  const form = useForm({ defaultValues: defaults });
  const value = useWatch({ control: form.control, name: "starts_on" });

  return (
    <Form {...form}>
      <DateRangeWidget
        field={START}
        model={MODEL}
        value={value}
        options={{
          end_field: "ends_on",
          presets: presets as never,
        }}
        onChange={(next) => {
          form.setValue("starts_on", next as string | null);
          onValues(form.getValues());
        }}
      />
    </Form>
  );
}

describe("DateRangeWidget", () => {
  it("shows both fields as one range", () => {
    render(
      <TwoFields
        defaults={{ starts_on: "2026-12-03", ends_on: "2026-12-09" }}
        onValues={() => {}}
      />,
    );

    expect(
      screen.getByRole("button", { name: /Dec 3\s–\s9, 2026/ }),
    ).toBeTruthy();
    expect(screen.getByText("widgets.date_range.days:7")).toBeTruthy();
  });

  it("fills the start and end field with two clicks", async () => {
    const user = userEvent.setup();
    const onValues = vi.fn();

    render(
      <TwoFields
        defaults={{ starts_on: null, ends_on: null }}
        onValues={onValues}
      />,
    );

    await user.click(screen.getByText("widgets.date_range.placeholder"));
    await user.click(dayButton(/December 9(th)?, 2026/));
    // One day picked: nothing saved yet.
    expect(onValues).not.toHaveBeenCalled();
    await user.click(dayButton(/December 3(rd)?, 2026/));

    expect(onValues).toHaveBeenLastCalledWith({
      starts_on: "2026-12-03",
      ends_on: "2026-12-09",
    });
  });

  it("picks a preset", async () => {
    const user = userEvent.setup();
    const onValues = vi.fn();

    render(
      <TwoFields
        defaults={{ starts_on: null, ends_on: null }}
        onValues={onValues}
      />,
    );

    await user.click(screen.getByText("widgets.date_range.placeholder"));
    await user.click(
      screen.getByRole("button", {
        name: "widgets.date_range.presets.next_month",
      }),
    );

    expect(onValues).toHaveBeenLastCalledWith({
      starts_on: "2026-12-01",
      ends_on: "2026-12-31",
    });
  });

  it("keeps a first day alone as an open range when closed", async () => {
    const user = userEvent.setup();
    const onValues = vi.fn();

    render(
      <TwoFields
        defaults={{ starts_on: null, ends_on: null }}
        onValues={onValues}
      />,
    );

    await user.click(screen.getByText("widgets.date_range.placeholder"));
    await user.click(dayButton(/December 3(rd)?, 2026/));
    await user.keyboard("{Escape}");

    expect(onValues).toHaveBeenLastCalledWith({
      starts_on: "2026-12-03",
      ends_on: null,
    });
  });

  it("edits a single range value", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    function Single() {
      const [value, setValue] = useState<unknown>({
        lower: "2026-12-03",
        upper: "2026-12-09",
      });
      return (
        <DateRangeWidget
          field={START}
          value={value}
          options={{ presets: [] }}
          onChange={(next) => {
            setValue(next);
            onChange(next);
          }}
        />
      );
    }

    render(<Single />);

    await user.click(screen.getByRole("button", { name: /Dec 3\s–\s9, 2026/ }));
    expect(screen.queryByRole("group")).toBeNull();
    await user.click(dayButton(/December 10(th)?, 2026/));
    await user.click(dayButton(/December 12(th)?, 2026/));

    expect(onChange).toHaveBeenLastCalledWith({
      lower: "2026-12-10",
      upper: "2026-12-12",
    });

    await user.click(
      screen.getByRole("button", { name: /Dec 10\s–\s12, 2026/ }),
    );
    await user.click(screen.getByRole("button", { name: "common.clear" }));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });
});

describe("DateRangeFormat", () => {
  const format = (options: Record<string, unknown> = {}) => ({
    name: FieldFormat.DateRangeFormat,
    options,
  });

  it("writes a range, an open end and the length", () => {
    const { rerender } = render(
      <FormatRenderer
        value={{ lower: "2026-12-03", upper: "2026-12-09" }}
        format={format({ show_length: true })}
      />,
    );
    expect(
      screen.getByText(/^Dec 3\s–\s9, 2026 · widgets.date_range.days:7$/),
    ).toBeTruthy();

    rerender(
      <FormatRenderer
        value={{ lower: "2026-12-03", upper: null }}
        format={format()}
      />,
    );
    expect(
      screen.getByText("widgets.date_range.from:Dec 3, 2026"),
    ).toBeTruthy();

    rerender(
      <FormatRenderer
        value={{ lower: null, upper: "2026-12-09" }}
        format={format({ style: "short" })}
      />,
    );
    expect(screen.getByText("widgets.date_range.until:Dec 9")).toBeTruthy();
  });

  it("highlights ranges that ended, are coming or include today", () => {
    const highlights = {
      highlight_past: { color: "gray", label: "Over" },
      highlight_future: { color: "blue", label: "Coming" },
      highlight_current: { color: "green", label: "Now" },
    };
    const color = (lower: string | null, upper: string | null) => {
      const { container, unmount } = render(
        <FormatRenderer value={{ lower, upper }} format={format(highlights)} />,
      );
      const found = container
        .querySelector("[data-highlight]")
        ?.getAttribute("data-highlight");
      unmount();
      return found ?? null;
    };

    // Today is Sunday, November 29, 2026.
    expect(color("2026-11-20", "2026-11-28")).toBe("gray");
    expect(color("2026-11-30", "2026-12-02")).toBe("blue");
    expect(color("2026-11-29", "2026-11-29")).toBe("green");
    expect(color("2026-11-20", "2026-11-29")).toBe("green");
    // An open end never ends; an open start has always begun.
    expect(color("2026-01-01", null)).toBe("green");
    expect(color(null, "2026-11-28")).toBe("gray");
    expect(color(null, "2026-12-01")).toBe("green");

    render(
      <FormatRenderer
        value={{ lower: "2026-11-20", upper: "2026-11-28" }}
        format={format(highlights)}
      />,
    );
    expect(screen.getByText("(Over)")).toBeTruthy();
  });

  it("leaves ranges alone without the highlight for them", () => {
    const { container } = render(
      <FormatRenderer
        value={{ lower: "2026-11-20", upper: "2026-11-28" }}
        format={format({ highlight_current: { color: "green" } })}
      />,
    );
    expect(container.querySelector("[data-highlight]")).toBeNull();
  });

  it("shows nothing without a day", () => {
    const { container } = render(
      <FormatRenderer value={null} format={format()} />,
    );
    expect(container.textContent).toBe("");
  });
});

describe("DateRangeFilter", () => {
  it("filters on a preset's days", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    render(
      <DateRangeFilter
        field={START}
        name="starts_on_range"
        model={MODEL}
        values={{}}
        onChange={onChange}
        defaultOpen
      />,
    );

    await user.click(
      screen.getByRole("button", {
        name: "widgets.date_range.presets.last_7_days",
      }),
    );

    expect(onChange).toHaveBeenLastCalledWith({
      gte: "2026-11-23",
      lte: "2026-11-29",
    });
  });

  it("filters on two picked days", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    render(
      <DateRangeFilter
        field={START}
        name="starts_on_range"
        model={MODEL}
        values={{}}
        onChange={onChange}
        defaultOpen
      />,
    );

    await user.click(dayButton(/November 2(nd)?, 2026/));
    expect(onChange).not.toHaveBeenCalled();
    await user.click(dayButton(/November 5(th)?, 2026/));

    expect(onChange).toHaveBeenLastCalledWith({
      gte: "2026-11-02",
      lte: "2026-11-05",
    });
  });
});
