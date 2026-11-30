import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MonthRangeFilter } from "@/components/filters/month-range-filter";
import { FormatRenderer } from "@/components/formats/renderer";
import { MonthPicker } from "@/components/ui/month-picker";
import { MonthWidget } from "@/components/widgets/month-widget";
import {
  isFuture,
  isMonthInRange,
  isPast,
  lastDayValue,
  monthValue,
} from "@/lib/format-month";
import { getCellKind } from "@/lib/table-edit";
import {
  FieldFormat,
  FieldType,
  FieldWidget,
  type Model,
  type ModelField,
} from "@/types";

const useAdminInfoMock = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: useAdminInfoMock,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "en" },
  }),
}));

beforeEach(() => {
  useAdminInfoMock.mockReturnValue({ data: { formats: {}, widgets: {} } });
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 29, 12));
});

afterEach(() => {
  vi.useRealTimers();
});

const FIELD = {
  type: FieldType.MonthField,
  verbose_name: "Published in",
  required: false,
} as ModelField;

function ControlledWidget({
  initial,
  field = FIELD,
  options,
  onChange,
}: {
  initial: string | null;
  field?: ModelField;
  options?: { min_date?: string; max_date?: string };
  onChange: (value: string | null) => void;
}) {
  const [value, setValue] = useState(initial);

  return (
    <MonthWidget
      field={field}
      value={value}
      options={options}
      onChange={(next) => {
        setValue(next);
        onChange(next);
      }}
    />
  );
}

describe("format-month", () => {
  it("names a month by its first and last day", () => {
    expect(monthValue(new Date(2026, 2, 17))).toBe("2026-03-01");
    expect(lastDayValue(new Date(2026, 1, 3))).toBe("2026-02-28");
    expect(lastDayValue(new Date(2028, 1, 3))).toBe("2028-02-29");
  });

  it("offers a month with a day between the limits", () => {
    const month = new Date(2026, 10, 1);

    expect(isMonthInRange(month, new Date(2026, 10, 15))).toBe(true);
    expect(isMonthInRange(month, undefined, new Date(2026, 10, 1))).toBe(true);
    expect(isMonthInRange(month, new Date(2026, 11, 1))).toBe(false);
    expect(isMonthInRange(month, undefined, new Date(2026, 9, 31))).toBe(false);
  });

  it("tells the past by month, day or moment", () => {
    const now = new Date(2026, 10, 29, 12);

    expect(isPast(new Date(2026, 10, 1), "month", now)).toBe(false);
    expect(isPast(new Date(2026, 9, 1), "month", now)).toBe(true);
    expect(isPast(new Date(2026, 10, 29), "day", now)).toBe(false);
    expect(isPast(new Date(2026, 10, 28), "day", now)).toBe(true);
    expect(isPast(new Date(2026, 10, 29, 11), "moment", now)).toBe(true);
  });

  it("tells the future by month, day or moment", () => {
    const now = new Date(2026, 10, 29, 12);

    expect(isFuture(new Date(2026, 10, 30), "month", now)).toBe(false);
    expect(isFuture(new Date(2026, 11, 1), "month", now)).toBe(true);
    expect(isFuture(new Date(2026, 10, 29, 23), "day", now)).toBe(false);
    expect(isFuture(new Date(2026, 10, 30), "day", now)).toBe(true);
    expect(isFuture(new Date(2026, 10, 29, 13), "moment", now)).toBe(true);
    expect(isFuture(new Date(2026, 10, 29, 11), "moment", now)).toBe(false);
  });
});

describe("MonthPicker", () => {
  it("picks the first day of a month and steps years", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<MonthPicker selected={new Date(2026, 2, 1)} onSelect={onSelect} />);

    expect(screen.getByRole("button", { name: "March 2026" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "common.next_year" }));
    await user.click(screen.getByRole("button", { name: "May 2027" }));

    expect(onSelect).toHaveBeenCalledWith(new Date(2027, 4, 1));
  });

  it("jumps through the year grid", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<MonthPicker onSelect={onSelect} />);

    await user.click(
      screen.getByRole("button", { name: "widgets.month_picker.pick_year" }),
    );
    expect(screen.getByText("2016 – 2027")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", {
        name: "widgets.month_picker.previous_years",
      }),
    );
    await user.click(screen.getByRole("button", { name: "2008" }));
    await user.click(screen.getByRole("button", { name: "January 2008" }));

    expect(onSelect).toHaveBeenCalledWith(new Date(2008, 0, 1));
  });

  it("offers only the months between the limits", () => {
    render(
      <MonthPicker
        startMonth={new Date(2026, 2, 15)}
        endMonth={new Date(2026, 10, 29)}
      />,
    );

    expect(
      screen.getByRole("button", { name: "February 2026" }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "March 2026" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "November 2026" })).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "December 2026" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "common.next_year" }),
    ).toHaveAttribute("aria-disabled", "true");
  });
});

describe("MonthWidget", () => {
  it("shows the month in full and saves the first day of the pick", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ControlledWidget initial="2026-03-01" onChange={onChange} />);

    await user.click(screen.getByRole("button", { name: "March 2026" }));
    await user.click(screen.getByRole("button", { name: "May 2026" }));

    expect(onChange).toHaveBeenCalledWith("2026-05-01");
    expect(screen.getByText("May 2026")).toBeInTheDocument();
  });

  it("picks this month and clears an optional field", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ControlledWidget initial={null} onChange={onChange} />);

    await user.click(screen.getByText("widgets.month_picker.placeholder"));
    expect(screen.queryByText("common.clear")).not.toBeInTheDocument();
    await user.click(screen.getByText("widgets.month_picker.this_month"));
    expect(onChange).toHaveBeenLastCalledWith("2026-11-01");

    await user.click(screen.getByText("November 2026"));
    await user.click(screen.getByText("common.clear"));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it("offers no Clear on a required field", async () => {
    const user = userEvent.setup();
    render(
      <ControlledWidget
        initial="2026-03-01"
        field={{ ...FIELD, required: true }}
        onChange={vi.fn()}
      />,
    );

    await user.click(screen.getByText("March 2026"));
    expect(screen.queryByText("common.clear")).not.toBeInTheDocument();
  });

  it("disables This month outside the limits", async () => {
    const user = userEvent.setup();
    render(
      <ControlledWidget
        initial={null}
        options={{ max_date: "2026-06-30" }}
        onChange={vi.fn()}
      />,
    );

    await user.click(screen.getByText("widgets.month_picker.placeholder"));
    expect(
      screen.getByRole("button", { name: "widgets.month_picker.this_month" }),
    ).toBeDisabled();
  });
});

describe("month and past formats", () => {
  function renderFormat(
    value: string,
    name: FieldFormat,
    options?: Record<string, unknown>,
    display?: "cell" | "field",
  ) {
    return render(
      <FormatRenderer
        value={value}
        field={FIELD}
        format={{ name, options }}
        display={display}
      />,
    );
  }

  it("shows a short month in a table and a long one in a field", () => {
    renderFormat("2026-03-01", FieldFormat.MonthFormat);
    expect(screen.getByText("Mar 2026")).toBeInTheDocument();

    renderFormat("2026-03-01", FieldFormat.MonthFormat, undefined, "field");
    expect(screen.getByText("March 2026")).toBeInTheDocument();
  });

  it("follows an explicit style", () => {
    renderFormat("2026-03-01", FieldFormat.MonthFormat, { style: "numeric" });
    expect(screen.getByText("03/2026")).toBeInTheDocument();
  });

  const EXPIRED = { color: "red", label: "Expired" };
  const SCHEDULED = { color: "blue", label: "Scheduled" };

  it("highlights months before this one in the color and label asked", () => {
    const { container } = renderFormat("2026-10-01", FieldFormat.MonthFormat, {
      highlight_past: EXPIRED,
    });
    expect(container.querySelector("[data-highlight=red]")).toHaveClass(
      "text-red-700",
    );
    expect(screen.getByText("(Expired)")).toBeInTheDocument();
  });

  it("highlights without a label", () => {
    const { container } = renderFormat("2026-10-01", FieldFormat.MonthFormat, {
      highlight_past: { color: "gray" },
    });
    expect(container.querySelector("[data-highlight=gray]")).toHaveClass(
      "text-zinc-700",
    );
    expect(container.querySelector(".sr-only")).toBeNull();
  });

  it("leaves this month and plain formats alone", () => {
    const { container } = renderFormat("2026-11-01", FieldFormat.MonthFormat, {
      highlight_past: EXPIRED,
      highlight_future: SCHEDULED,
    });
    renderFormat("2025-01-01", FieldFormat.MonthFormat);
    expect(container.querySelector("[data-highlight]")).toBeNull();
    expect(screen.queryByText("(Expired)")).not.toBeInTheDocument();
  });

  it("highlights months after this one with highlight_future", () => {
    renderFormat("2026-12-01", FieldFormat.MonthFormat, {
      highlight_past: EXPIRED,
      highlight_future: SCHEDULED,
    });
    renderFormat("2026-10-01", FieldFormat.MonthFormat, {
      highlight_future: SCHEDULED,
    });
    expect(screen.getAllByText("(Scheduled)")).toHaveLength(1);
    expect(screen.queryByText("(Expired)")).not.toBeInTheDocument();
  });

  it("highlights past and future dates and date-times", () => {
    const both = { highlight_past: EXPIRED, highlight_future: SCHEDULED };

    renderFormat("2026-11-28", FieldFormat.DateFormat, both);
    renderFormat("2026-11-29", FieldFormat.DateFormat, both);
    renderFormat("2026-11-30", FieldFormat.DateFormat, both);
    renderFormat("2026-11-29T11:00:00", FieldFormat.DateTimeFormat, both);
    renderFormat("2026-11-29T13:00:00", FieldFormat.DateTimeFormat, both);

    expect(screen.getAllByText("(Expired)")).toHaveLength(2);
    expect(screen.getAllByText("(Scheduled)")).toHaveLength(2);
  });
});

describe("MonthRangeFilter", () => {
  it("filters from the first day of From to the last day of To", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <MonthRangeFilter
        field={FIELD}
        name="published_in"
        model={{} as Model}
        values={{ gte: "2026-01-01" }}
        onChange={onChange}
        defaultOpen
      />,
    );

    expect(screen.getAllByText("Jan 2026")).toHaveLength(2);

    await user.click(
      screen.getByRole("button", { name: "list_view.filters.to" }),
    );
    await user.click(screen.getByRole("button", { name: "June 2026" }));

    expect(onChange).toHaveBeenCalledWith({ lte: "2026-06-30" });
  });
});

describe("table cells", () => {
  it("edit a MonthField or a MonthWidget with the month picker", () => {
    expect(getCellKind({ type: FieldType.MonthField } as ModelField)).toBe(
      "month",
    );
    expect(
      getCellKind({
        type: FieldType.DateField,
        widget_class: FieldWidget.MonthWidget,
      } as ModelField),
    ).toBe("month");
  });
});
