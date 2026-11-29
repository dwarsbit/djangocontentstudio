// The demo's custom widget and format (demo/blog/studio_widgets.py).
// A plain ES module, no build step: the admin provides "react" and its
// own modules, so createElement stands in for JSX.
import { createElement as h, useState } from "react";
import { registerFormat, registerWidget } from "@content-studio/admin";
import { Badge, Input } from "@content-studio/ui";

const HANDLE = /^@?[\w.]+@[\w-]+(\.[\w-]+)+$/;

function FediverseHandle({ value, onChange, id, error, setError, ...aria }) {
  const [text, setText] = useState(value ?? "");

  return h(
    "div",
    { style: { display: "flex", gap: "0.5rem", alignItems: "center" } },
    h(Input, {
      ...aria,
      id,
      value: text,
      placeholder: "@you@example.social",
      onChange(event) {
        const next = event.target.value.trim();
        setText(event.target.value);
        // Saved with a leading @; an empty field is fine.
        onChange(next ? (next.startsWith("@") ? next : `@${next}`) : "");
        setError(
          next && !HANDLE.test(next)
            ? "Enter a handle like @you@example.social."
            : null,
        );
      },
    }),
    value && !error ? h(Badge, { tone: "green" }, "Valid") : null,
  );
}

function Bar({ value, options, emptyValue }) {
  if (value === null || value === undefined) {
    return h("span", null, emptyValue ?? "");
  }

  const share = Math.min(1, Number(value) / (options.max || 1));

  return h(
    "span",
    {
      title: `${value} of ${options.max}`,
      style: { display: "inline-flex", alignItems: "center", gap: "0.5rem" },
    },
    h(
      "span",
      {
        style: {
          width: "4rem",
          height: "0.375rem",
          borderRadius: "999px",
          background: "var(--muted)",
          overflow: "hidden",
        },
      },
      h("span", {
        "data-testid": "bar-fill",
        style: {
          display: "block",
          height: "100%",
          width: `${share * 100}%`,
          background: "var(--primary)",
        },
      }),
    ),
    h("span", null, String(value)),
  );
}

registerWidget("demo.FediverseHandle", FediverseHandle);
registerFormat("demo.Bar", Bar);
