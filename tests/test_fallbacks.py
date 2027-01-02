"""
Tests for fallback values (ModelStudio.fallbacks):
declaring them, the values list rows and the edit page show, the
endpoint the edit form asks with its values, filling on_save fallbacks
when saving, and the system checks.
"""

import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from content_studio.checks import check_content_studio
from content_studio.fallbacks import (
    Fallback,
    describe_path,
    get_fallbacks,
    serialize_fallbacks,
)
from content_studio.settings import cs_settings
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.admin import GuideAdmin, TaskAdmin
from tests.testapp.models import Guide, Project, Task, Team

TASKS = "/api/content/testapp.task"


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return client


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser("admin", password="x")


@pytest.fixture
def people(db):
    return {
        name: User.objects.create_user(name, password="x")
        for name in ("maya", "jonas", "ruben", "priya")
    }


@pytest.fixture
def projects(people):
    team = Team.objects.create(name="Web", manager=people["ruben"])

    return {
        "relaunch": Project.objects.create(
            name="Website relaunch", lead=people["maya"], team=team
        ),
        "spring": Project.objects.create(name="Spring campaign", lead=people["priya"]),
        "intranet": Project.objects.create(name="Intranet", team=team),
        "orphan": Project.objects.create(name="Orphan"),
    }


def studio():
    return cs_settings.ADMIN_SITE._registry[Task]


def messages_for(check_id):
    return [m.msg for m in check_content_studio() if m.id == check_id]


# Declaring


def test_fallback_takes_paths_a_label_and_a_mode():
    fallback = Fallback("project.lead", "project.team.manager", label="Lead")

    assert fallback.paths == ("project.lead", "project.team.manager")
    assert fallback.label == "Lead"
    assert fallback.on_save is False
    assert fallback.fields == ["project"]


@pytest.mark.parametrize("paths", [(), ("",), ("project..lead",), (3,)])
def test_fallback_refuses_paths_that_are_not_dotted_names(paths):
    with pytest.raises(ValueError):
        Fallback(*paths)


def test_paths_resolve_in_order(projects, people):
    fallback = Fallback("project.lead", "project.team.manager")

    assert fallback.resolve(Task(project=projects["relaunch"])) == people["maya"]
    assert fallback.resolve(Task(project=projects["intranet"])) == people["ruben"]
    assert fallback.resolve(Task(project=projects["orphan"])) is None
    assert fallback.resolve(Task()) is None


def test_the_admin_info_describes_the_fallbacks():
    info = serialize_fallbacks(studio())

    assert {name: info[name] for name in ("assignee", "reviewer")} == {
        "assignee": {
            "label": "Project lead",
            "source": "Project lead",
            "on_save": False,
            "fields": ["project"],
            "empty": None,
        },
        "reviewer": {
            "label": None,
            "source": "Project › Lead",
            "on_save": True,
            "fields": ["project"],
            "empty": None,
        },
    }


def test_paths_are_described_by_their_fields():
    assert describe_path(Task, "project.team.manager") == "Project › Team › Manager"


# List rows and the edit page


def test_list_rows_carry_the_values_empty_columns_fall_back_to(
    superuser, projects, people
):
    Task.objects.create(
        title="Announce", project=projects["relaunch"], reviewer=people["jonas"]
    )
    Task.objects.create(
        title="Redirects",
        project=projects["relaunch"],
        assignee=people["jonas"],
        reviewer=people["jonas"],
    )
    Task.objects.create(
        title="Intranet", project=projects["intranet"], reviewer=people["jonas"]
    )
    Task.objects.create(
        title="Nobody", project=projects["orphan"], reviewer=people["jonas"]
    )

    response = client_for(superuser).get(TASKS)
    rows = {row["title"]: row for row in response.json()["results"]}

    announce = rows["Announce"]
    assert announce["assignee"] is None
    assert announce["__fallbacks__"]["assignee"] == {
        "value": {"id": people["maya"].pk, "__str__": "maya"},
        "source": "Project lead",
    }
    # A value of its own needs no fallback.
    assert "assignee" not in rows["Redirects"]["__fallbacks__"]
    # The second path.
    assert rows["Intranet"]["__fallbacks__"]["assignee"]["value"]["__str__"] == (
        "ruben"
    )
    # Nowhere to fall back to.
    assert rows["Nobody"]["__fallbacks__"]["assignee"] is None


def test_list_rows_fetch_the_fallbacks_with_the_rows(superuser, projects, people):
    client = client_for(superuser)

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert client.get(TASKS).status_code == 200
        return len(queries)

    Task.objects.create(
        title="1", project=projects["relaunch"], reviewer=people["jonas"]
    )
    one = count()

    for index in range(5):
        Task.objects.create(
            title=f"more {index}",
            project=projects["intranet" if index % 2 else "spring"],
            reviewer=people["jonas"],
        )

    assert count() == one


def test_the_edit_page_gets_the_fallbacks_of_empty_fields(superuser, projects, people):
    task = Task.objects.create(
        title="Announce", project=projects["relaunch"], reviewer=people["jonas"]
    )

    data = client_for(superuser).get(f"{TASKS}/{task.pk}").json()

    assert data["__fallbacks__"]["assignee"]["value"]["__str__"] == "maya"
    # The reviewer has a value of its own.
    assert "reviewer" not in data["__fallbacks__"]


# The edit form's values


def resolve(user, values, **data):
    return client_for(user).post(
        f"{TASKS}/fallbacks", {"values": values, **data}, format="json"
    )


def test_the_form_values_resolve_the_fallbacks(superuser, projects, people):
    response = resolve(superuser, {"project": {"id": projects["spring"].pk}})

    assert response.status_code == 200, response.data
    assert response.data["assignee"]["value"]["__str__"] == "priya"
    assert response.data["reviewer"] == {
        "value": {"id": people["priya"].pk, "__str__": "priya"},
        "source": "Project › Lead",
    }


def test_the_form_values_take_plain_keys_and_empty_values(superuser, projects):
    assert (
        resolve(superuser, {"project": projects["intranet"].pk}).data["assignee"][
            "value"
        ]["__str__"]
        == "ruben"
    )
    assert resolve(
        superuser, {"project": None}, fields=["assignee", "reviewer"]
    ).data == {"assignee": None, "reviewer": None}
    assert resolve(superuser, {"project": {"id": 999999}}).data["assignee"] is None


def test_fields_left_out_of_the_values_come_from_the_object(
    superuser, projects, people
):
    task = Task.objects.create(
        title="Announce", project=projects["relaunch"], reviewer=people["jonas"]
    )

    response = resolve(superuser, {}, id=task.pk, fields=["assignee"])

    assert response.data == {
        "assignee": {
            "value": {"id": people["maya"].pk, "__str__": "maya"},
            "source": "Project lead",
        }
    }


def test_the_form_values_must_be_an_object(superuser):
    assert resolve(superuser, "project").status_code == 400


def test_resolving_needs_view_or_add_permission(people, projects):
    people["jonas"].is_staff = True
    people["jonas"].save()

    response = resolve(people["jonas"], {"project": projects["spring"].pk})

    assert response.status_code == 403


# Saving


def test_rules_keep_the_field_empty(superuser, projects, people):
    response = client_for(superuser).post(
        TASKS,
        {
            "title": "Announce",
            "project": {"id": projects["relaunch"].pk},
            "assignee": None,
            "reviewer": {"id": people["jonas"].pk},
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    assert Task.objects.get().assignee is None


def test_on_save_fallbacks_fill_an_empty_field(superuser, projects, people):
    client = client_for(superuser)
    response = client.post(
        TASKS,
        {
            "title": "Announce",
            "project": {"id": projects["relaunch"].pk},
            "reviewer": None,
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    task = Task.objects.get()
    assert task.reviewer == people["maya"]

    # Every save while it is empty.
    task.project = projects["spring"]
    task.save()
    response = client.patch(f"{TASKS}/{task.pk}", {"reviewer": None}, format="json")

    assert response.status_code == 200, response.data
    task.refresh_from_db()
    assert task.reviewer == people["priya"]


def test_on_save_fallbacks_keep_a_value_of_its_own(superuser, projects, people):
    response = client_for(superuser).post(
        TASKS,
        {
            "title": "Announce",
            "project": {"id": projects["relaunch"].pk},
            "reviewer": {"id": people["jonas"].pk},
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    assert Task.objects.get().reviewer == people["jonas"]


def test_a_required_field_without_a_fallback_value_is_refused(superuser, projects):
    response = client_for(superuser).post(
        TASKS,
        {
            "title": "Announce",
            "project": {"id": projects["orphan"].pk},
            "reviewer": None,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "reviewer" in response.data


# Other kinds of fields


@pytest.fixture
def relaunch(projects, people):
    project = projects["relaunch"]
    project.deadline = datetime.date(2027, 3, 1)
    project.priority = "high"
    project.hourly_rate = Decimal("85.50")
    project.billable = True
    project.description = "Move the site to the new platform and redirect old URLs"
    project.save()
    project.members.set([people["jonas"], people["priya"]])
    return project


def test_values_of_every_kind_resolve(relaunch, people):
    task = Task.objects.create(
        title="Announce", project=relaunch, reviewer=people["jonas"]
    )
    fallbacks = TaskAdmin.fallbacks

    def resolve(name):
        return fallbacks[name].resolve(task, Task._meta.get_field(name))

    assert resolve("due_date") == datetime.date(2027, 3, 1)
    assert resolve("priority") == "high"
    assert resolve("hourly_rate") == Decimal("85.50")
    assert resolve("billable") is True
    assert resolve("seo_title") == "Announce"
    assert set(resolve("watchers")) == {people["jonas"], people["priya"]}
    # A date and time from a date: its midnight.
    starts_at = resolve("starts_at")
    assert starts_at.date() == datetime.date(2027, 3, 1)
    assert (starts_at.hour, starts_at.minute) == (0, 0)


def test_a_choice_the_field_does_not_have_is_skipped(relaunch, people):
    relaunch.priority = "low"
    relaunch.save()
    task = Task(project=relaunch)

    assert (
        TaskAdmin.fallbacks["priority"].resolve(task, Task._meta.get_field("priority"))
        is None
    )


def test_list_rows_show_values_of_every_kind(superuser, relaunch, people):
    Task.objects.create(title="Announce", project=relaunch, reviewer=people["jonas"])

    row = client_for(superuser).get(TASKS).json()["results"][0]

    assert row["__fallbacks__"]["due_date"] == {
        "value": "2027-03-01",
        "source": "Project › Deadline",
    }
    assert row["__fallbacks__"]["priority"]["value"] == "high"
    # Many-to-many values come in the database's order.
    assert sorted(
        user["__str__"] for user in row["__fallbacks__"]["watchers"]["value"]
    ) == ["jonas", "priya"]


def test_a_many_to_many_field_with_items_of_its_own_needs_no_fallback(
    superuser, relaunch, people
):
    task = Task.objects.create(
        title="Announce", project=relaunch, reviewer=people["jonas"]
    )
    task.watchers.set([people["maya"]])

    data = client_for(superuser).get(f"{TASKS}/{task.pk}").json()

    assert "watchers" not in data["__fallbacks__"]
    assert data["__fallbacks__"]["billable"]["value"] is True
    assert data["__fallbacks__"]["seo_title"]["value"] == "Announce"


def test_the_form_values_resolve_every_kind(superuser, relaunch, people):
    response = resolve(
        superuser,
        {"title": "Launch day", "project": relaunch.pk, "watchers": []},
        fields=["seo_title", "due_date", "hourly_rate", "watchers"],
    )

    assert response.status_code == 200, response.data
    assert response.data["seo_title"]["value"] == "Launch day"
    assert response.data["due_date"]["value"] == "2027-03-01"
    assert response.data["hourly_rate"]["value"] == "85.50"
    assert len(response.data["watchers"]["value"]) == 2


def test_the_form_reads_a_many_to_many_field_of_its_own(superuser, people):
    """A path of one many-to-many field reads the form's items."""
    original = TaskAdmin.fallbacks
    TaskAdmin.fallbacks = {**original, "followers": Fallback("watchers")}

    try:
        response = resolve(
            superuser,
            {"watchers": [{"id": people["maya"].pk}]},
            fields=["followers"],
        )
    finally:
        TaskAdmin.fallbacks = original

    assert [user["__str__"] for user in response.data["followers"]["value"]] == ["maya"]


def test_rules_keep_many_to_many_fields_and_values_empty(superuser, relaunch, people):
    response = client_for(superuser).post(
        TASKS,
        {
            "title": "Announce",
            "project": {"id": relaunch.pk},
            "reviewer": {"id": people["jonas"].pk},
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    task = Task.objects.get()
    assert list(task.watchers.all()) == []
    assert task.due_date is None
    assert task.seo_title == ""
    assert task.billable is None


def test_on_save_copies_values_and_cuts_long_text(superuser, relaunch, people):
    response = client_for(superuser).post(
        TASKS,
        {"title": "Announce", "project": {"id": relaunch.pk}, "reviewer": None},
        format="json",
    )

    assert response.status_code == 201, response.data
    task = Task.objects.get()
    assert task.hourly_rate == Decimal("85.50")
    # Cut to the field's 20 characters, ending in an ellipsis.
    assert task.summary == "Move the site to th…"
    assert len(task.summary) == 20
    assert set(task.followers.all()) == {people["jonas"], people["priya"]}


def test_on_save_fills_a_many_to_many_field_sent_empty(superuser, relaunch, people):
    client = client_for(superuser)
    task = Task.objects.create(
        title="Announce", project=relaunch, reviewer=people["jonas"]
    )
    task.followers.set([people["maya"]])

    # Items of its own stay.
    response = client.patch(f"{TASKS}/{task.pk}", {"title": "Launch"}, format="json")
    assert response.status_code == 200, response.data
    assert list(task.followers.all()) == [people["maya"]]

    response = client.patch(f"{TASKS}/{task.pk}", {"followers": []}, format="json")
    assert response.status_code == 200, response.data
    assert set(task.followers.all()) == {people["jonas"], people["priya"]}


def test_translated_fields_fall_back_in_each_language(monkeypatch):
    monkeypatch.setattr(
        GuideAdmin, "fallbacks", {"body": Fallback("title")}, raising=False
    )
    studio_ = cs_settings.ADMIN_SITE._registry[Guide]

    fallbacks = get_fallbacks(studio_)

    assert fallbacks["body"].paths == ("title",)
    assert fallbacks["body_nl"].paths == ("title_nl",)
    assert fallbacks["body_de"].paths == ("title_de",)


# System checks


def test_checks_accept_the_test_studio():
    assert messages_for("content_studio.E072") == []


@pytest.mark.parametrize(
    "fallbacks, message",
    [
        ({"assignee": "project.lead"}, "must map field names to Fallback"),
        ({"nope": Fallback("project.lead")}, "not a field of Task"),
        ({"title": Fallback("project.lead")}, "leads to a relation, not to text"),
        ({"id": Fallback("project")}, "cannot take a fallback"),
        ({"reviewer": Fallback("project.lead")}, "must be null=True"),
        ({"assignee": Fallback("project.name")}, "leads to text, not to a relation"),
        ({"assignee": Fallback("project.name.lead")}, "does not follow foreign keys"),
        ({"assignee": Fallback("project.team")}, "leads to Team, not to User"),
        ({"due_date": Fallback("project.name")}, "leads to text, not to a date"),
        (
            {"watchers": Fallback("project.lead")},
            "leads to a relation, not to a many-to-many field",
        ),
        ({"hourly_rate": Fallback("project.deadline")}, "leads to a date, not to"),
        ({"assignee": Fallback("assignee")}, "starts at the field itself"),
    ],
)
def test_checks_report_fallbacks_that_cannot_work(monkeypatch, fallbacks, message):
    monkeypatch.setattr(TaskAdmin, "fallbacks", fallbacks)

    errors = messages_for("content_studio.E072")

    assert any(message in error for error in errors), errors


def test_checks_report_a_field_the_form_never_leaves_empty(monkeypatch):
    monkeypatch.setattr(TaskAdmin, "fallbacks", {"project": Fallback("project")})
    monkeypatch.setattr(Task._meta.get_field("project"), "blank", False)

    errors = messages_for("content_studio.E072")

    assert any("not blank=True" in error for error in errors), errors


def test_checks_want_a_dict(monkeypatch):
    monkeypatch.setattr(TaskAdmin, "fallbacks", [Fallback("project.lead")])

    assert messages_for("content_studio.E072") == [
        "TaskAdmin.fallbacks must be a dict of field names to Fallback(...)."
    ]
