import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MediaFormat } from "@/components/formats/media-format";
import {
  PreviewBadge,
  previewKindOf,
  Thumb,
} from "@/components/media-library/file-meta";
import type { MediaItem } from "@/types";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

function makeItem(overrides: Partial<MediaItem> = {}): MediaItem {
  return {
    id: "1",
    folder: null,
    name: "manual.pdf",
    thumbnail: "/thumbs/manual-small.webp",
    file: "/media/manual",
    tags: [],
    alt_text: "",
    type: "file",
    size: 2048,
    ...overrides,
  };
}

const badge = (container: HTMLElement) =>
  container.querySelector("[data-slot=preview-badge]");

describe("PDF and video thumbnails", () => {
  it("knows what a thumbnail that is not an image's shows", () => {
    expect(previewKindOf(makeItem())).toBe("pdf");
    expect(previewKindOf(makeItem({ type: "video" }))).toBe("video");
    expect(previewKindOf(makeItem({ type: "image" }))).toBeNull();
    expect(previewKindOf(makeItem({ thumbnail: null }))).toBeNull();
  });

  it("marks a video with a play badge and a PDF with its label", () => {
    const video = render(<PreviewBadge item={makeItem({ type: "video" })} />);
    expect(badge(video.container)?.getAttribute("data-kind")).toBe("video");

    const pdf = render(<PreviewBadge item={makeItem()} />);
    expect(badge(pdf.container)?.textContent).toBe("PDF");

    const image = render(<PreviewBadge item={makeItem({ type: "image" })} />);
    expect(badge(image.container)).toBeNull();
  });

  it("shows a PDF's or video's thumbnail in list rows", () => {
    const { container } = render(<Thumb item={makeItem({ type: "video" })} />);

    expect(container.querySelector("img")?.getAttribute("src")).toBe(
      "/thumbs/manual-small.webp",
    );
    expect(badge(container)?.getAttribute("data-kind")).toBe("video");
  });

  it("shows the icon without a thumbnail", () => {
    const { container } = render(
      <Thumb item={makeItem({ type: "audio", thumbnail: null })} />,
    );

    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("svg")).not.toBeNull();
  });

  it("shows a related PDF's thumbnail in tables", () => {
    const { container } = render(<MediaFormat value={makeItem()} />);

    expect(container.querySelector("img")?.getAttribute("src")).toBe(
      "/thumbs/manual-small.webp",
    );
  });

  it("shows no image for a related file without a thumbnail", () => {
    const { container } = render(
      <MediaFormat value={makeItem({ thumbnail: null })} />,
    );

    expect(container.querySelector("img")).toBeNull();
  });
});
