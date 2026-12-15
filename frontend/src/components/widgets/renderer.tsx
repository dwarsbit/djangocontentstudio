import { type ComponentType, useContext, useMemo } from "react";

import { ResourcePathContext } from "@/components/content-editor/resource-path";
import { useAdminInfo } from "@/hooks/use-admin-info";
import {
  FieldWidget,
  type Model,
  type ModelField,
  type WidgetConfig,
} from "@/types";

import { BlockEditorWidget } from "./block-editor";
import { BlockWidget } from "./block-field-widget";
import { BlockListWidget } from "./block-widget/block-widget";
import { CheckboxWidget } from "./checkbox-widget";
import { CodeWidget, JSONWidget } from "./code-widget";
import { ColorPickerWidget } from "./color-picker-widget";
import { CountryWidget } from "./country-widget";
import { CoverImageWidget } from "./cover-image-widget/cover-image-widget";
import { CustomWidget } from "./custom-widget";
import { DateRangeWidget } from "./date-range-widget";
import { DateTimeWidget } from "./date-time-widget";
import { DateWidget } from "./date-widget";
import { DurationWidget } from "./duration-widget";
import { EmbedWidget } from "./embed-widget";
import { FallbackFrame } from "./fallback-frame";
import { FallbackWidget } from "./fallback-widget";
import { FileWidget } from "./file-widget";
import { ForeignKeyWidget } from "./foreign-key-widget";
import { IconPickerWidget } from "./icon-picker-widget";
import { InputWidget } from "./input-widget";
import { JSONSchemaWidget } from "./json-schema-widget";
import { KeyValueWidget } from "./key-value-widget";
import { ListWidget } from "./list-widget";
import { ManyMediaWidget } from "./many-media-widget";
import { ManyToManyWidget } from "./many-to-many-widget";
import { MapWidget } from "./map-widget";
import { MarkdownWidget } from "./markdown-widget";
import { MediaWidget } from "./media-widget";
import { MoneyWidget } from "./money-widget";
import { MonthWidget } from "./month-widget";
import { MultiSelectWidget } from "./multi-select-widget";
import { PasswordWidget } from "./password-widget";
import { PermissionMatrixWidget } from "./permission-matrix-widget";
import { RadioButtonWidget } from "./radio-button-widget";
import { RangeWidget } from "./range-widget";
import { RatingWidget } from "./rating-widget";
import { RichTextWidget } from "./rich-text-widget";
import { SelectWidget } from "./select-widget";
import { SliderWidget } from "./slider-widget";
import { SlugWidget } from "./slug-widget";
import { SwitchWidget } from "./switch-widget";
import { TagWidget } from "./tag-widget";
import { TextAreaWidget } from "./text-area-widget";
import { TimeWidget } from "./time-widget";
import { ToggleGroupWidget } from "./toggle-group-widget";
import { EmailWidget, PhoneWidget, URLWidget } from "./typed-input-widgets";
import { URLPathWidget } from "./url-path-widget";

type WidgetComponent = ComponentType<{
  value: unknown;
  onChange(value: unknown): void;
  model: Model;
  field: ModelField;
  name: string;
  options?: Record<string, unknown>;
  // Form control wiring: the id associates the control with its label
  // (clicking the label toggles checkbox- and switch-based widgets);
  // the aria props tie help text and errors to the control.
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}>;

// Widget value shapes are model-defined at runtime; each widget instantiates
// `WidgetProps<T>` with its concrete type. This registry is the single point
// where those per-widget types meet the `unknown` values the form hands the
// renderer, so it is asserted once here rather than weakened with `any`
// in every widget.
const WIDGETS = {
  [FieldWidget.BlockWidget]: BlockWidget,
  [FieldWidget.BlockEditorWidget]: BlockEditorWidget,
  [FieldWidget.BlockListWidget]: BlockListWidget,
  [FieldWidget.CheckboxWidget]: CheckboxWidget,
  [FieldWidget.CodeWidget]: CodeWidget,
  [FieldWidget.ColorPickerWidget]: ColorPickerWidget,
  [FieldWidget.CountryWidget]: CountryWidget,
  [FieldWidget.CoverImageWidget]: CoverImageWidget,
  [FieldWidget.DateWidget]: DateWidget,
  [FieldWidget.DateRangeWidget]: DateRangeWidget,
  [FieldWidget.DateTimeWidget]: DateTimeWidget,
  [FieldWidget.DurationWidget]: DurationWidget,
  [FieldWidget.EmailWidget]: EmailWidget,
  [FieldWidget.EmbedWidget]: EmbedWidget,
  [FieldWidget.FileWidget]: FileWidget,
  [FieldWidget.ForeignKeyWidget]: ForeignKeyWidget,
  [FieldWidget.IconPickerWidget]: IconPickerWidget,
  [FieldWidget.InputWidget]: InputWidget,
  [FieldWidget.JSONSchemaWidget]: JSONSchemaWidget,
  [FieldWidget.JSONWidget]: JSONWidget,
  [FieldWidget.KeyValueWidget]: KeyValueWidget,
  [FieldWidget.ListWidget]: ListWidget,
  [FieldWidget.MarkdownWidget]: MarkdownWidget,
  [FieldWidget.ManyToManyWidget]: ManyToManyWidget,
  [FieldWidget.MapWidget]: MapWidget,
  [FieldWidget.ManyMediaWidget]: ManyMediaWidget,
  [FieldWidget.MediaWidget]: MediaWidget,
  [FieldWidget.MoneyWidget]: MoneyWidget,
  [FieldWidget.MonthWidget]: MonthWidget,
  [FieldWidget.MultiSelectWidget]: MultiSelectWidget,
  [FieldWidget.PasswordWidget]: PasswordWidget,
  [FieldWidget.PermissionMatrixWidget]: PermissionMatrixWidget,
  [FieldWidget.PhoneWidget]: PhoneWidget,
  [FieldWidget.RadioButtonWidget]: RadioButtonWidget,
  [FieldWidget.RangeWidget]: RangeWidget,
  [FieldWidget.RatingWidget]: RatingWidget,
  [FieldWidget.RichTextWidget]: RichTextWidget,
  [FieldWidget.SelectWidget]: SelectWidget,
  [FieldWidget.SliderWidget]: SliderWidget,
  [FieldWidget.SlugWidget]: SlugWidget,
  [FieldWidget.SwitchWidget]: SwitchWidget,
  [FieldWidget.TagWidget]: TagWidget,
  [FieldWidget.TextAreaWidget]: TextAreaWidget,
  [FieldWidget.TimeWidget]: TimeWidget,
  [FieldWidget.ToggleGroupWidget]: ToggleGroupWidget,
  [FieldWidget.URLPathWidget]: URLPathWidget,
  [FieldWidget.URLWidget]: URLWidget,
} as Partial<Record<FieldWidget, WidgetComponent>>;

// Text inputs: a fallback shows as their placeholder.
const TEXT_WIDGETS = new Set<WidgetComponent | undefined>([
  WIDGETS[FieldWidget.InputWidget],
  WIDGETS[FieldWidget.TextAreaWidget],
  WIDGETS[FieldWidget.EmailWidget],
  WIDGETS[FieldWidget.URLWidget],
  WIDGETS[FieldWidget.PhoneWidget],
  WIDGETS[FieldWidget.MarkdownWidget],
]);

export function WidgetRenderer({
  value,
  onChange,
  model,
  name,
  widget: widgetOverride,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  value: unknown;
  onChange(value: unknown): void;
  model: Model;
  name: string;
  // Widget override from the form field's configuration.
  widget?: WidgetConfig | null;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}) {
  const { data: info } = useAdminInfo();
  const resourcePath = useContext(ResourcePathContext);
  const field = model.fields[name];
  const widget: WidgetConfig | null =
    widgetOverride ??
    field.widget ??
    (field.widget_class ? { name: field.widget_class } : null) ??
    info?.widgets[field.type] ??
    null;
  const widgetClass = widget?.name ?? null;

  const WidgetComp = useMemo<WidgetComponent>(() => {
    if (widgetClass === null) {
      return WIDGETS[FieldWidget.InputWidget] ?? FallbackWidget;
    }
    if (widgetClass === FieldWidget.InputWidget && field.choices) {
      return WIDGETS[FieldWidget.SelectWidget] ?? FallbackWidget;
    }
    return WIDGETS[widgetClass] ?? FallbackWidget;
  }, [field.choices, widgetClass]);

  if (widget && widgetClass === FieldWidget.CustomWidget) {
    return (
      <CustomWidget
        config={widget}
        value={value}
        onChange={onChange}
        field={field}
        name={name}
        id={id}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
      />
    );
  }

  const renderWidget = (current: unknown, placeholder?: string) => (
    <WidgetComp
      value={current}
      onChange={onChange}
      model={model}
      field={field}
      name={name}
      options={
        placeholder ? { ...widget?.options, placeholder } : widget?.options
      }
      id={id}
      aria-describedby={ariaDescribedBy}
      aria-invalid={ariaInvalid}
    />
  );

  // A field with a fallback (ModelStudio.fallbacks), in an editor: the
  // foreign key picker shows it itself.
  if (
    resourcePath !== null &&
    model.admin?.fallbacks?.[name] &&
    WidgetComp !== WIDGETS[FieldWidget.ForeignKeyWidget]
  ) {
    return (
      <FallbackFrame
        model={model}
        name={name}
        value={value}
        onChange={onChange}
        textLike={TEXT_WIDGETS.has(WidgetComp)}
        render={renderWidget}
      />
    );
  }

  return renderWidget(value);
}
