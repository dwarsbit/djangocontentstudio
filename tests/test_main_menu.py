"""
The main menu: nested model groups with links and buttons in them
(E073, W006), and the editor's favorites (MenuFavorite, api/favorites)
and Recent settings in the discover data.
"""

from contextlib import contextmanager

from django.contrib.auth import models as auth_models
from django.test import TestCase, override_settings
from django.utils import timezone

from content_studio.admin import ModelGroup, admin_site, get_site_extensions
from content_studio.checks import check_content_studio
from content_studio.extensions import MainMenuButton, MainMenuLink, UserMenuLink
from content_studio.preferences.models import MenuFavorite
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.models import Article, Category, Note, Review


class PingButton(MainMenuButton):
    def handle(self, request):
        return "Pong"


@contextmanager
def model_groups(groups, extensions=None):
    original_groups = admin_site.model_groups
    original_extensions = admin_site.extensions
    admin_site.model_groups = groups
    admin_site.extensions = extensions

    try:
        yield
    finally:
        admin_site.model_groups = original_groups
        admin_site.extensions = original_extensions


def errors(check_id):
    return [str(m) for m in check_content_studio() if m.id == check_id]


class NestedGroupTests(TestCase):
    def setUp(self):
        self.user = auth_models.User.objects.create_superuser(
            username="admin", email="a@example.com", password="x"
        )
        self.client.defaults["HTTP_AUTHORIZATION"] = (
            f"Bearer {create_access_token(self.user)}"
        )

    def test_subgroups_links_and_buttons_keep_their_order(self):
        link = MainMenuLink("/reports/", "Reports", icon="ph-bold ph-chart-bar")
        button = PingButton(label="Ping")
        groups = [
            ModelGroup(
                "shop",
                models=[
                    Article,
                    ModelGroup("more", label="More", collapsed=True, models=[Note]),
                    link,
                    button,
                    Category,
                ],
            )
        ]

        with model_groups(groups):
            data = self.client.get("/api/discover").json()

        group = data["model_groups"][0]
        # Every model, the subgroup's included, for the palette and the
        # notification settings.
        self.assertEqual(
            group["models"], ["testapp.article", "testapp.note", "testapp.category"]
        )
        self.assertEqual(
            [item["type"] for item in group["items"]],
            ["model", "group", "extension", "extension", "model"],
        )
        subgroup = group["items"][1]["group"]
        self.assertEqual(subgroup["label"], "More")
        self.assertTrue(subgroup["collapsed"])
        self.assertEqual(
            subgroup["items"], [{"type": "model", "model": "testapp.note"}]
        )
        self.assertEqual(group["items"][2]["extension_id"], str(link.extension_id))

        # The links and buttons in groups are sent with the extensions.
        ids = [extension["extension_id"] for extension in data["extensions"]]
        self.assertIn(str(link.extension_id), ids)
        self.assertIn(str(button.extension_id), ids)

    def test_a_button_in_a_group_runs(self):
        button = PingButton(label="Ping")

        with model_groups([ModelGroup("tools", models=[button])]):
            response = self.client.post(f"/api/extensions/{button.extension_id}/run")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Pong")

    def test_a_link_in_both_places_is_listed_once(self):
        link = MainMenuLink("/reports/", "Reports")

        with model_groups([ModelGroup("shop", models=[link])], extensions=[link]):
            self.assertEqual(get_site_extensions(admin_site), [link])
            self.assertEqual(errors("content_studio.E003"), [])

    def test_unregistered_model_in_a_subgroup_warns(self):
        groups = [ModelGroup("shop", models=[ModelGroup("more", models=[Review])])]

        with model_groups(groups):
            warnings = errors("content_studio.W006")

        self.assertTrue(any("testapp.review" in w for w in warnings))

    def test_groups_nest_one_level(self):
        groups = [
            ModelGroup(
                "a",
                models=[ModelGroup("b", models=[ModelGroup("c", models=[Article])])],
            )
        ]

        with model_groups(groups):
            found = errors("content_studio.E073")

        self.assertTrue(any("'c' is inside the subgroup 'b'" in e for e in found))

    def test_other_items_are_errors(self):
        groups = [
            ModelGroup("a", models=[Article, "testapp.note", UserMenuLink("/x/", "X")])
        ]

        with model_groups(groups):
            found = errors("content_studio.E073")

        self.assertEqual(len(found), 2)
        self.assertTrue(any("'str'" in e for e in found))
        self.assertTrue(any("'UserMenuLink'" in e for e in found))

    def test_group_names_are_unique(self):
        groups = [
            ModelGroup("shop", models=[Article]),
            ModelGroup("other", models=[ModelGroup("shop", models=[Note])]),
        ]

        with model_groups(groups):
            found = errors("content_studio.E073")

        self.assertTrue(any("2 model groups are named 'shop'" in e for e in found))

    def test_valid_groups_pass(self):
        groups = [
            ModelGroup(
                "shop",
                models=[Article, ModelGroup("more", models=[Note]), PingButton("Ping")],
            )
        ]

        with model_groups(groups):
            self.assertEqual(errors("content_studio.E073"), [])


class FavoritesTests(TestCase):
    def setUp(self):
        self.user = auth_models.User.objects.create_superuser(
            username="admin", email="a@example.com", password="x"
        )
        self.client.defaults["HTTP_AUTHORIZATION"] = (
            f"Bearer {create_access_token(self.user)}"
        )
        self.article = Article.objects.create(title="Hello")

    def star(self, model, object_id=None):
        return self.client.post(
            "/api/favorites",
            {"model": model, "object_id": object_id},
            content_type="application/json",
        )

    def test_discover_reports_favorites_and_recent(self):
        data = self.client.get("/api/discover").json()

        self.assertEqual(data["favorites"], {"enabled": True, "stored": True})
        self.assertEqual(data["recent"], {"limit": 5, "stored": True, "show": True})

        with override_settings(
            CONTENT_STUDIO={"MAIN_MENU_FAVORITES": False, "MAIN_MENU_RECENT": 0}
        ):
            data = self.client.get("/api/discover").json()

        self.assertEqual(data["favorites"], {"enabled": False, "stored": False})
        self.assertEqual(data["recent"], {"limit": 0, "stored": True, "show": True})

    def test_star_a_model_and_an_object(self):
        response = self.star("testapp.category")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["title"], "Categories")
        self.assertIsNone(response.json()["object_id"])

        response = self.star("testapp.article", self.article.pk)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["object_id"], str(self.article.pk))
        self.assertEqual(response.json()["title"], "Hello")

        # Starring again returns the favorite there is.
        again = self.star("testapp.article", self.article.pk)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(MenuFavorite.objects.count(), 2)

        listed = self.client.get("/api/favorites").json()
        self.assertEqual(
            [(f["model"], f["title"]) for f in listed],
            [("testapp.category", "Categories"), ("testapp.article", "Hello")],
        )

    def test_unknown_models_and_objects_are_not_found(self):
        self.assertEqual(self.star("testapp.nothing").status_code, 404)
        self.assertEqual(self.star("not a label").status_code, 404)
        self.assertEqual(self.star("testapp.article", 999).status_code, 404)
        self.assertEqual(self.star("testapp.article", "abc").status_code, 404)

    def test_models_without_view_permission_are_hidden(self):
        staff = auth_models.User.objects.create_user(
            username="staff", password="x", is_staff=True
        )
        MenuFavorite.objects.create(user=staff, model="testapp.article")
        client = self.client_class(
            HTTP_AUTHORIZATION=f"Bearer {create_access_token(staff)}"
        )

        self.assertEqual(client.get("/api/favorites").json(), [])
        self.assertEqual(
            client.post(
                "/api/favorites",
                {"model": "testapp.category"},
                content_type="application/json",
            ).status_code,
            404,
        )

    def test_objects_the_studio_refuses_are_hidden(self):
        from unittest import mock

        self.star("testapp.article", self.article.pk)
        studio = admin_site._registry[Article]

        def has_view_permission(request, obj=None):
            return obj is None or obj.title != "Hello"

        with mock.patch.object(studio, "has_view_permission", has_view_permission):
            self.assertEqual(self.client.get("/api/favorites").json(), [])
            # Starred again: not found, like an unknown object.
            MenuFavorite.objects.all().delete()
            self.assertEqual(
                self.star("testapp.article", self.article.pk).status_code, 404
            )

    def test_trashed_objects_are_hidden_and_deleted_ones_dropped(self):
        note = Note.objects.create(title="Draft")
        self.star("testapp.note", note.pk)
        self.star("testapp.article", self.article.pk)

        note.removed_at = timezone.now()
        note.save()
        self.assertEqual(
            [f["model"] for f in self.client.get("/api/favorites").json()],
            ["testapp.article"],
        )
        # In the trash it stays a favorite, for when it is restored.
        self.assertEqual(MenuFavorite.objects.count(), 2)

        self.article.delete()
        self.assertEqual(self.client.get("/api/favorites").json(), [])
        self.assertEqual(MenuFavorite.objects.count(), 1)

    def test_order_and_remove(self):
        first = self.star("testapp.category").json()["id"]
        second = self.star("testapp.article", self.article.pk).json()["id"]

        response = self.client.post(
            "/api/favorites/order",
            {"ids": [second, first]},
            content_type="application/json",
        )
        self.assertEqual([f["id"] for f in response.json()], [second, first])

        self.assertEqual(
            self.client.delete(f"/api/favorites/{second}").status_code, 204
        )
        self.assertEqual(
            [f["id"] for f in self.client.get("/api/favorites").json()], [first]
        )

    def test_others_favorites_cannot_be_removed(self):
        other = auth_models.User.objects.create_superuser(
            username="other", email="o@example.com", password="x"
        )
        favorite = MenuFavorite.objects.create(user=other, model="testapp.article")

        self.assertEqual(
            self.client.delete(f"/api/favorites/{favorite.pk}").status_code, 404
        )
        self.assertTrue(MenuFavorite.objects.filter(pk=favorite.pk).exists())
        self.assertEqual(self.client.get("/api/favorites").json(), [])

    def test_turned_off(self):
        with override_settings(CONTENT_STUDIO={"MAIN_MENU_FAVORITES": False}):
            self.assertEqual(self.client.get("/api/favorites").status_code, 404)
