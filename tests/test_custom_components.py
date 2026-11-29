"""
Tests for custom widgets and formats: CustomWidget and CustomFormat,
their system check (E069), the admin page's import map and the runtime
modules the frontend build writes.
"""

import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import models as auth_models
from django.db import models
from django.test import SimpleTestCase, TestCase, override_settings

from content_studio import custom_components, views
from content_studio.admin import admin_site
from content_studio.checks import check_custom_components
from content_studio.form import Field, TableColumn
from content_studio.formats import CustomFormat
from content_studio.serializers import ModelSerializer
from content_studio.widgets import CustomWidget

REPO = Path(__file__).resolve().parent.parent


class StarMapWidget(CustomWidget):
    component = "acme.StarMap"
    js = "acme/star-map.js"

    def __init__(self, *, zoom: int = 3, label=None):
        self.zoom = zoom
        self.label = label

    def get_options(self):
        return {"zoom": self.zoom, "label": self.label}


class SparklineFormat(CustomFormat):
    component = "acme.Sparkline"
    js = "acme/sparkline.mjs"


def site_with(widgets=None, formats=None, studios=()):
    return SimpleNamespace(
        default_widget_mapping=widgets or {},
        default_format_mapping=formats or {},
        _registry={i: studio for i, studio in enumerate(studios)},
    )


def studio(**attrs):
    return SimpleNamespace(**{"model": None, **attrs})


class ClassTests(SimpleTestCase):
    def test_serializes_with_component_script_and_options(self):
        self.assertEqual(
            StarMapWidget(zoom=5).serialize(),
            {
                "name": "CustomWidget",
                "component": "acme.StarMap",
                "script": "/static/acme/star-map.js",
                # Unset options are left out, like the built-ins'.
                "options": {"zoom": 5},
            },
        )
        self.assertEqual(
            SparklineFormat().serialize(),
            {
                "name": "CustomFormat",
                "component": "acme.Sparkline",
                "script": "/static/acme/sparkline.mjs",
                "options": {},
            },
        )

    def test_the_script_url_goes_through_the_storage(self):
        with mock.patch.object(
            custom_components.staticfiles_storage,
            "url",
            return_value="/static/acme/star-map.abc123.js",
        ):
            self.assertEqual(
                StarMapWidget().serialize()["script"], "/static/acme/star-map.abc123.js"
            )

        # A file a manifest lacks still gets a URL; E069 reports it.
        with mock.patch.object(
            custom_components.staticfiles_storage, "url", side_effect=ValueError
        ):
            self.assertEqual(
                StarMapWidget().serialize()["script"], "/static/acme/star-map.js"
            )

    def test_bad_component_names_fail_when_the_class_is_defined(self):
        for name in ("", "acme StarMap", "acme..Map", ".Map", "1acme", 3):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "component"),
            ):
                type("Bad", (CustomWidget,), {"component": name})

    def test_bad_scripts_fail_when_the_class_is_defined(self):
        for js in (
            "https://cdn.example.com/x.js",
            "//cdn.example.com/x.js",
            "/static/x.js",
            "../x.js",
            "acme/../x.js",
            "acme/x.ts",
            "",
        ):
            with self.subTest(js=js), self.assertRaisesRegex(ValueError, "js"):
                type("Bad", (CustomFormat,), {"js": js})

    def test_a_subclass_may_leave_both_for_a_further_subclass(self):
        class Base(CustomWidget):
            js = "acme/widgets.js"

        class Concrete(Base):
            component = "acme.Concrete"

        self.assertEqual(Concrete().serialize()["script"], "/static/acme/widgets.js")

        with self.assertRaisesRegex(ValueError, "component"):
            Base().serialize()

    def test_custom_classes_are_widgets_and_formats(self):
        from content_studio.checks import mapping_errors

        site = site_with(widgets={models.CharField: StarMapWidget}, formats={})
        site.default_format_mapping = {models.CharField: SparklineFormat}

        self.assertEqual(mapping_errors(site), [])


class ChecksTests(SimpleTestCase):
    def setUp(self):
        self.static = tempfile.TemporaryDirectory()
        root = Path(self.static.name)
        (root / "acme").mkdir()
        (root / "acme" / "star-map.js").write_text("")
        (root / "acme" / "sparkline.mjs").write_text("")
        self.override = override_settings(STATICFILES_DIRS=[str(root)])
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self.static.cleanup()

    def errors(self, site):
        return custom_components.errors(site, CustomWidget) + custom_components.errors(
            site, CustomFormat
        )

    def test_the_default_site_passes(self):
        self.assertEqual(check_custom_components(), [])

    def test_used_classes_with_their_files_pass(self):
        site = site_with(
            widgets={models.CharField: StarMapWidget},
            studios=[
                studio(
                    edit_main=[Field("title", widget=StarMapWidget(zoom=2))],
                    table_display=[TableColumn("views", format=SparklineFormat)],
                )
            ],
        )

        self.assertEqual(self.errors(site), [])

    def test_a_missing_file(self):
        class Missing(CustomFormat):
            component = "acme.Missing"
            js = "acme/missing.js"

        site = site_with(
            studios=[studio(table_display=[TableColumn("views", format=Missing)])]
        )

        self.assertEqual(
            self.errors(site),
            [
                "Missing.js names the static file 'acme/missing.js', which no "
                "static files finder has."
            ],
        )

    def test_the_base_class_and_unset_attributes(self):
        class NoScript(CustomWidget):
            component = "acme.NoScript"

        site = site_with(
            widgets={models.CharField: CustomWidget},
            studios=[studio(edit_main=[Field("title", widget=NoScript)])],
        )

        self.assertEqual(
            self.errors(site),
            [
                "default_widget_mapping[<class 'django.db.models.fields.CharField'>]: "
                "use a subclass of CustomWidget that sets component and js.",
                "NoScript (SimpleNamespace field 'title') does not set js.",
            ],
        )

    def test_one_name_for_two_scripts(self):
        class Other(CustomWidget):
            component = "acme.StarMap"
            js = "acme/sparkline.mjs"

        class SameScript(CustomWidget):
            component = "acme.StarMap"
            js = "acme/star-map.js"

        site = site_with(
            studios=[
                studio(
                    edit_main=[
                        Field("a", widget=StarMapWidget),
                        Field("b", widget=SameScript),
                        Field("c", widget=Other),
                    ]
                )
            ]
        )

        [error] = self.errors(site)
        self.assertIn("both use the component name 'acme.StarMap'", error)

    def test_the_check_reports_e069(self):
        class Missing(CustomWidget):
            component = "acme.Missing"
            js = "acme/missing.js"

        with mock.patch.dict(
            admin_site.default_widget_mapping, {models.SlugField: Missing}
        ):
            self.assertEqual(
                [message.id for message in check_custom_components()],
                ["content_studio.E069"],
            )

    def test_model_field_classes_are_checked(self):
        class Missing(CustomWidget):
            component = "acme.Missing"
            js = "acme/missing.js"

        field = models.CharField(max_length=10)
        field.name = "handle"
        field.widget_class = Missing
        model = type(
            "Thing",
            (),
            {
                "_meta": SimpleNamespace(
                    get_fields=lambda: [field], label_lower="acme.thing"
                )
            },
        )

        site = site_with(studios=[studio(model=model)])

        self.assertEqual(len(self.errors(site)), 1)


class ModelFieldTests(SimpleTestCase):
    def test_a_custom_widget_class_on_a_model_field_sends_its_config(self):
        field = models.CharField(max_length=10)
        field.widget_class = StarMapWidget
        field.format_class = SparklineFormat

        data = ModelSerializer(auth_models.User).get_field(field)

        self.assertEqual(data["widget_class"], "CustomWidget")
        self.assertEqual(data["widget"]["component"], "acme.StarMap")
        self.assertEqual(data["format_class"], "CustomFormat")
        self.assertEqual(data["format"]["component"], "acme.Sparkline")


class ImportMapTests(TestCase):
    def test_the_page_maps_the_shared_modules(self):
        html = self.client.get("/").content.decode()
        token = views.asset_token()

        match = re.search(r'<script type="importmap">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        # Before the app's own module, which loads custom scripts.
        self.assertLess(html.index("importmap"), html.index("assets/index.js"))

        imports = json.loads(match.group(1))["imports"]
        self.assertEqual(
            imports["react"], f"/static/content_studio/runtime/react.js?v={token}"
        )
        self.assertEqual(
            set(imports),
            {
                "react",
                "react/jsx-runtime",
                "react/jsx-dev-runtime",
                "react-dom",
                "@content-studio/admin",
                "@content-studio/ui",
            },
        )

    def test_the_map_cannot_end_the_script_tag(self):
        with mock.patch.object(
            custom_components, "script_url", return_value="/static/</script>"
        ):
            self.assertNotIn("</script>", custom_components.import_map("t"))

    def test_the_frontend_lists_the_same_modules(self):
        """runtime/modules.ts and RUNTIME_MODULES name the same files."""
        source = (REPO / "frontend/src/runtime/modules.ts").read_text()

        package = source.split("PACKAGE_MODULES = {")[1].split("}")[0]
        files = dict(re.findall(r'"?([@\w/.-]+)"?: "([\w-]+)"', package))
        files.update(re.findall(r'"(@content-studio/\w+)": \{ file: "(\w+)"', source))

        self.assertEqual(files, custom_components.RUNTIME_MODULES)

    def test_signed_in_info_sends_custom_mappings(self):
        user = auth_models.User.objects.create_superuser("admin", "a@b.c", "x")
        from content_studio.token_backends.jwt import create_access_token

        client = self.client_class(
            HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}"
        )

        with mock.patch.dict(
            admin_site.default_widget_mapping, {models.SlugField: StarMapWidget}
        ):
            widgets = client.get("/api/info").json()["widgets"]

        self.assertEqual(widgets["SlugField"]["component"], "acme.StarMap")
