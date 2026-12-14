from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone
from djmoney.money import Money

from demo.blog.models import Article, Category, City, Country, Gear, Review

DEMO_PASSWORD = "admin1234"


class Command(BaseCommand):
    help = "Seed the demo project with staff users and sample content."

    def add_arguments(self, parser):
        parser.add_argument(
            "--showcase",
            action="store_true",
            help=(
                "Replace the demo content with a complete, realistic magazine "
                "with images, for screenshots and demos. The e2e suite uses "
                "the plain seed."
            ),
        )

    def handle(self, *args, **options):
        if options["showcase"]:
            from demo.blog.showcase.seed import run

            run(self.stdout, DEMO_PASSWORD)
            return

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username="admin",
            defaults={"is_staff": True, "is_superuser": True},
        )
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
            self.stdout.write("Created staff user 'admin'.")

        # A second author, so the foreign key filter has a choice to make.
        editor, created = user_model.objects.get_or_create(
            username="editor",
            defaults={"is_staff": True},
        )
        if created:
            editor.set_password(DEMO_PASSWORD)
            editor.save(update_fields=["password"])
            self.stdout.write("Created staff user 'editor'.")

        categories = {
            slug: Category.objects.get_or_create(
                name=name, defaults={"position": position}
            )[0]
            for position, (slug, name) in enumerate(
                (
                    ("general", "General"),
                    ("technology", "Technology"),
                    ("opinion", "Opinion"),
                ),
                start=1,
            )
        }

        if not Article.objects.exists():
            now = timezone.now()

            # An article with reviews in a manual order, for reordering.
            ordered = Article.objects.create(
                title="Reviews in order",
                body="Seeded sample article with ordered reviews.",
                author=user,
                created_by=user,
            )
            for position, text in enumerate(
                ("First review", "Second review", "Third review"), start=1
            ):
                Review.objects.create(article=ordered, text=text, position=position)

            # Sample articles with varied values, so every filter type has
            # something to find: status choices, boolean, number range,
            # date range, foreign key and many to many.
            samples = [
                (
                    "Behind the scenes with Content Studio",
                    Article.Status.DRAFT,
                    editor,
                    False,
                    5,
                    None,
                    ["technology"],
                ),
                (
                    "Opinion: the admin interface needs a refresh",
                    Article.Status.PUBLISHED,
                    editor,
                    True,
                    75,
                    now - timedelta(days=9),
                    ["opinion", "technology"],
                ),
                # Scheduled: goes live in three days.
                (
                    "Tips and tricks for inlines",
                    Article.Status.DRAFT,
                    user,
                    False,
                    42,
                    now + timedelta(days=3),
                    ["technology"],
                ),
                (
                    "A quiet week in the studio",
                    Article.Status.PUBLISHED,
                    user,
                    False,
                    8,
                    now - timedelta(days=60),
                    [],
                ),
            ]
            # Drafts at different stages, for the board.
            draft_stages = iter([Article.Stage.WRITING, Article.Stage.READY])
            for title, status, author, featured, views, published_at, slugs in samples:
                article = Article.objects.create(
                    title=title,
                    body=f"Seeded sample article: {title}.",
                    status=status,
                    stage=(
                        Article.Stage.DONE
                        if status == Article.Status.PUBLISHED
                        else next(draft_stages)
                    ),
                    author=author,
                    created_by=user,
                    featured=featured,
                    views=views,
                    published_at=published_at,
                )
                for slug in slugs:
                    article.categories.add(categories[slug])
            self.stdout.write("Created sample articles.")

            # The demo article is created last, so it leads the pk-ordered
            # list and stays in the dashboard's latest-5 widget.
            article = Article.objects.create(
                title="Hello, Content Studio",
                slug="hello-content-studio",
                body="This article was created by the demo seed command.",
                meta_description="A first look at editing content in Content Studio.",
                video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                status=Article.Status.PUBLISHED,
                stage=Article.Stage.DONE,
                author=user,
                created_by=user,
                featured=True,
                featured_from=now.date() - timedelta(days=2),
                featured_until=now.date() + timedelta(days=5),
                views=120,
                published_at=now - timedelta(days=2),
            )
            article.categories.add(categories["general"])
            Review.objects.create(article=article, text="Nice first article!", stars=5)
            self.stdout.write("Created demo article.")

            if apps.is_installed("content_studio.notifications"):
                self.seed_notifications(user, editor, article)

        # Countries and their cities, for the meetups' dependent city picker.
        for country_name, city_names in (
            ("Netherlands", ("Amsterdam", "Rotterdam", "Utrecht")),
            ("Belgium", ("Antwerp", "Brussels", "Ghent")),
        ):
            country, _ = Country.objects.get_or_create(name=country_name)
            for city_name in city_names:
                City.objects.get_or_create(name=city_name, country=country)

        # Amsterdam's host hosts its meetups without a host of their own.
        City.objects.filter(name="Amsterdam", host=None).update(host=editor)

        # Gear with prices, countries and tags (django-money,
        # django-countries, django-taggit).
        for name, price, made_in, ships_to, tags in (
            (
                "Rain shell",
                Money("189.00", "EUR"),
                "NO",
                ["NL", "BE", "DE"],
                ["rain", "jackets"],
            ),
            ("Trail runners", Money("145.00", "USD"), "US", ["US", "CA"], ["shoes"]),
            (
                "Wool beanie",
                Money("29.50", "GBP"),
                "GB",
                ["GB", "IE", "NL", "FR"],
                ["wool", "winter"],
            ),
        ):
            gear, created = Gear.objects.get_or_create(
                name=name,
                defaults={"price": price, "made_in": made_in, "ships_to": ships_to},
            )
            if created:
                gear.tags.set(tags)

        self.stdout.write("Demo seed complete.")

    def seed_notifications(self, user, editor, article):
        """An unread notification for admin: the editor updated the demo
        article twice."""
        from django.contrib.contenttypes.models import ContentType

        from content_studio.notifications.models import Notification

        Notification.objects.create(
            recipient=user,
            event="content.updated",
            actor=editor,
            content_type=ContentType.objects.get_for_model(Article),
            object_id=str(article.pk),
            object_repr=str(article),
            count=2,
            key=f"{ContentType.objects.get_for_model(Article).pk}:{article.pk}",
        )
        self.stdout.write("Created a sample notification.")
