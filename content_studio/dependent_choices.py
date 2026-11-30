###
# Dependent choices: a field's options limited by other values of the
# same form, such as the cities of the chosen country.
#
# Field(limit_choices_to=...) takes a Q object over the related model in
# which F("<form field>") reads a value of the form, a ChoiceFilter for
# what a Q object cannot express, or DependentChoices for a field with
# choices. The admin asks for the options with the form's values as the
# editor changes them, clears a value that no longer fits, and checks
# the value again when the object is saved.
###
from typing import Any, Iterable, Mapping, Optional, Union

from django.core.exceptions import ValidationError
from django.db.models import F, Q, QuerySet
from django.db.models.expressions import Combinable

from .conditions import normalize

# ChoiceFilter and DependentChoices are public through content_studio.form.
__all__ = []


class DependentChoicesError(ValueError):
    """A limit_choices_to the admin cannot apply."""


class ChoiceFilter:
    """
    Limits a relation's options with Python, for what a Q object cannot
    express:

        class CitiesInRegion(ChoiceFilter):
            fields = ["country", "region"]

            def filter(self, queryset, values, request):
                return queryset.filter(region__in=regions_for(values))

        Field("city", limit_choices_to=CitiesInRegion())

    fields names the form values filter() reads. Values arrive as the
    form holds them: related objects as their primary key (a list for
    many-to-many fields), and None for empty fields. While one of them
    is empty, the field offers nothing and asks the editor to fill it in
    first, so filter() always gets every value.

    The queryset is what the field offers without the filter (the
    related studio's queryset, its search and tenant); filter() narrows
    it. It also runs when the object is saved, to check the chosen
    objects, so keep it fast and free of side effects.
    """

    # The form values filter() reads, by field name.
    fields: Union[list[str], tuple[str, ...]] = ()

    def __init__(self):
        if (
            isinstance(self.fields, str)
            or not self.fields
            or not all(isinstance(name, str) and name for name in self.fields)
        ):
            raise TypeError(
                f"{self.__class__.__name__}.fields must be a list of field "
                f"names; got {self.fields!r}."
            )

    def filter(self, queryset: QuerySet, values: dict[str, Any], request) -> QuerySet:
        raise NotImplementedError(
            "A choice filter needs a filter(queryset, values, request) method."
        )

    def __repr__(self):
        return f"<{self.__class__.__name__}: {', '.join(self.fields)}>"


class DependentChoices:
    """
    The choices of a field with choices, by the value of another field:

        Field("region", limit_choices_to=DependentChoices("country", {
            "nl": ["noord-holland", "zuid-holland"],
            "be": ["vlaanderen", "wallonie"],
        }))

    The keys are values of the other field (the primary key for a
    relation); the lists hold the field's own choice values, in the
    order of its choices. A value of the other field that is not in the
    mapping offers no choices.
    """

    def __init__(self, field: str, choices: Mapping[Any, Iterable[Any]]):
        if not isinstance(field, str) or not field or "__" in field:
            raise TypeError(
                f"DependentChoices needs the name of a field on the form; got "
                f"{field!r}."
            )

        if not isinstance(choices, Mapping):
            raise TypeError(
                "DependentChoices needs a mapping of the other field's values "
                f"to lists of choices; got {choices!r}."
            )

        self.field = field
        self.choices: dict[str, list[Any]] = {}

        for key, values in choices.items():
            if isinstance(values, (str, bytes)) or not hasattr(values, "__iter__"):
                raise TypeError(
                    f"DependentChoices({field!r}): the choices for {key!r} must "
                    f"be a list; got {values!r}."
                )
            self.choices[_key(key)] = [_choice(value) for value in values]

    @property
    def fields(self) -> list[str]:
        return [self.field]

    def allowed(self, values: dict[str, Any]) -> list[Any]:
        """The choice values the other field's value allows."""
        return list(self.choices.get(_key(values.get(self.field)), []))

    def __repr__(self):
        return f"<DependentChoices: {self.field}>"


# What limit_choices_to takes.
LimitChoicesTo = Optional[Union[Q, ChoiceFilter, DependentChoices]]


def _key(value) -> str:
    """A mapping key, as the browser compares it: as text."""
    value = normalize(value)

    if hasattr(value, "pk"):
        value = value.pk

    if isinstance(value, bool):
        return "true" if value else "false"

    return "" if value is None else str(value)


def _choice(value):
    """A choice value as JSON carries it."""
    if hasattr(value, "value") and not isinstance(value, (str, int, float)):
        # An enum member of TextChoices or IntegerChoices.
        return value.value

    return value


def validate(limit: LimitChoicesTo, owner: str) -> None:
    """Raise when a limit_choices_to value is not one the admin applies."""
    if limit is None:
        return

    if not isinstance(limit, (Q, ChoiceFilter, DependentChoices)):
        raise TypeError(
            f"{owner} limit_choices_to= must be a Q object, a ChoiceFilter or "
            f"DependentChoices; got {limit!r}."
        )

    try:
        names = referenced_fields(limit)
    except DependentChoicesError as error:
        raise ValueError(f"{owner} limit_choices_to=: {error}") from None

    if not names:
        raise ValueError(
            f'{owner} limit_choices_to= reads no form value: use F("<field>") '
            "in the Q object for the value it depends on, or the model field's "
            "own limit_choices_to for a fixed limit."
        )


def referenced_fields(limit: LimitChoicesTo) -> list[str]:
    """The form fields a limit reads, in order, without repeats."""
    if limit is None:
        return []

    if isinstance(limit, (ChoiceFilter, DependentChoices)):
        return list(dict.fromkeys(limit.fields))

    names: list[str] = []

    def visit_value(value):
        if isinstance(value, F):
            if "__" in value.name:
                raise DependentChoicesError(
                    f"F({value.name!r}) reads a related field; F() names a "
                    "field of the form."
                )
            names.append(value.name)
        elif isinstance(value, (list, tuple, set, frozenset)):
            for item in value:
                visit_value(item)
        elif isinstance(value, Combinable) and _has_f(value):
            raise DependentChoicesError(
                f"{value!r}: F() can only be used as a value of its own, not in "
                "an expression."
            )

    def visit(node):
        if isinstance(node, Q):
            for child in node.children:
                visit(child)
        elif isinstance(node, tuple) and len(node) == 2:
            visit_value(node[1])
        else:
            raise DependentChoicesError(
                f"{node!r} is not supported: use field lookups and Q objects."
            )

    visit(limit)

    return list(dict.fromkeys(names))


def _has_f(expression) -> bool:
    if isinstance(expression, F):
        return True

    return any(
        _has_f(source)
        for source in getattr(expression, "get_source_expressions", lambda: [])()
        if source is not None
    )


def serialize(limit: LimitChoicesTo) -> Optional[dict]:
    """
    What the admin needs in the browser: the form fields to watch, and
    for DependentChoices the choices per value, which it filters itself.
    """
    if limit is None:
        return None

    data: dict[str, Any] = {"fields": referenced_fields(limit)}

    if isinstance(limit, DependentChoices):
        data["choices"] = limit.choices

    if isinstance(limit, Q):
        prefill = _prefill(limit)
        if prefill:
            data["prefill"] = prefill

    return data


def _prefill(limit: Q) -> dict[str, str]:
    """
    The related model's fields a Q object sets to a form value outright
    (country=F("country"), and so on in an AND), so an object created
    from the picker starts with those values: {related field: form field}.
    """
    prefill: dict[str, str] = {}

    if limit.negated or limit.connector != Q.AND:
        return prefill

    for child in limit.children:
        if isinstance(child, Q):
            prefill.update(_prefill(child))
        elif isinstance(child, tuple) and isinstance(child[1], F):
            path = child[0].removesuffix("__exact")
            if "__" not in path:
                prefill[path] = child[1].name

    return prefill


def is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def missing_fields(limit: LimitChoicesTo, values: dict[str, Any]) -> list[str]:
    """The fields the limit reads that the form leaves empty."""
    return [name for name in referenced_fields(limit) if is_empty(values.get(name))]


def resolve(limit: Q, values: dict[str, Any]) -> Q:
    """The Q object with each F("<form field>") replaced by its value."""

    def value_of(value):
        if isinstance(value, F):
            return normalize(values.get(value.name))
        if isinstance(value, (list, tuple, set, frozenset)):
            return type(value)(value_of(item) for item in value)
        return value

    def visit(node):
        if isinstance(node, Q):
            return Q(
                *[visit(child) for child in node.children],
                _connector=node.connector,
                _negated=node.negated,
            )
        path, value = node
        return (path, value_of(value))

    return visit(limit)


def filter_queryset(limit, queryset, values: dict[str, Any], request):
    """
    The options of a relation for the form's values: queryset narrowed
    by the limit, or nothing while a value it reads is empty.
    """
    values = {name: normalize(values.get(name)) for name in referenced_fields(limit)}

    if missing_fields(limit, values):
        return queryset.none()

    if isinstance(limit, ChoiceFilter):
        return limit.filter(queryset, values, request)

    if isinstance(limit, Q):
        return queryset.filter(resolve(limit, values))

    raise TypeError(f"{limit!r} does not limit a relation.")


def allowed_choices(limit: DependentChoices, values: dict[str, Any]) -> list[Any]:
    """The choices of a field with choices for the form's values."""
    if missing_fields(limit, values):
        return []

    return limit.allowed(values)


def allows(limit, model_field, value, values: dict[str, Any], request) -> bool:
    """
    Whether a value fits the limit for the form's values: a related
    object (or the objects of a many-to-many field), or a choice. An
    empty value always fits; whether it may be empty is the field's own
    concern.
    """
    if is_empty(value):
        return True

    if isinstance(limit, DependentChoices):
        allowed = {_key(choice) for choice in allowed_choices(limit, values)}
        items = value if isinstance(value, (list, tuple, set)) else [value]
        return all(_key(item) in allowed for item in items)

    related_model = model_field.related_model
    items = value if isinstance(value, (list, tuple, set, QuerySet)) else [value]
    pks = {getattr(item, "pk", normalize(item)) for item in items}
    queryset = related_model._default_manager.all()

    try:
        found = filter_queryset(limit, queryset, values, request).filter(pk__in=pks)
        return found.count() == len(pks)
    except (ValueError, TypeError, ValidationError):
        # A value of the wrong type for a lookup (text for a primary
        # key) is a value that does not fit.
        return False


def error_message(model, names: Iterable[str]) -> str:
    """
    The save error for a value that does not fit the form's values:
    names are the fields the limit reads (their verbose names when a
    model is given, else names are the labels).
    """
    from django.utils.text import get_text_list
    from django.utils.translation import gettext as _

    labels = []

    for name in names:
        try:
            labels.append(str(model._meta.get_field(name).verbose_name))
        except Exception:
            labels.append(str(name))

    return _("This option is not available for the chosen %(fields)s.") % {
        "fields": get_text_list(labels, _("and"))
    }
