import { render, screen } from "@testing-library/react";
import { PiFileBold } from "react-icons/pi";
import { describe, expect, it } from "vitest";

import { ILLUSTRATIONS } from "@/components/illustrations/names";
import { EmptyState } from "@/components/ui/empty-state";
import { Illustration } from "@/components/ui/illustration";

describe("Illustration", () => {
  it.each(ILLUSTRATIONS)("draws %s as a decorative SVG", (name) => {
    const { container } = render(<Illustration name={name} />);
    const wrapper = container.querySelector(`[data-illustration="${name}"]`);

    expect(wrapper).not.toBeNull();
    expect(wrapper).toHaveAttribute("aria-hidden", "true");
    expect(wrapper).toHaveClass("dcs-illustration");

    const svg = wrapper!.querySelector("svg");
    expect(svg).not.toBeNull();
    expect(svg).toHaveAttribute("viewBox", "0 0 200 150");
    // Colors come from the theme, never from fixed values.
    expect(wrapper!.innerHTML).not.toMatch(/(fill|stroke)="#/);
  });
});

describe("EmptyState", () => {
  it("shows an illustration in place of the icon tile", () => {
    const { container } = render(
      <EmptyState
        illustration="content"
        title="No items yet"
        description="Articles you create show up here."
      />,
    );

    expect(screen.getByText("No items yet")).toBeInTheDocument();
    expect(
      container.querySelector('[data-illustration="content"]'),
    ).not.toBeNull();
  });

  it("keeps the icon tile without an illustration", () => {
    const { container } = render(
      <EmptyState icon={<PiFileBold />} title="No items yet" />,
    );

    expect(screen.getByText("No items yet")).toBeInTheDocument();
    expect(container.querySelector("[data-illustration]")).toBeNull();
    expect(container.querySelector("svg")).not.toBeNull();
  });
});
