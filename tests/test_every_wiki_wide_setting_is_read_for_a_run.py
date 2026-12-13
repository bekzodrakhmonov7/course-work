"""A run's folder holds every wiki-wide setting in force (spec: complex questions, "The run's folder"): every group
of wiki-wide settings the administration page has is one the harness reads before a run asks, so a group added later
is not left out of the folder without a word. Over the API's routes: a group is read and set as a whole at one path.
"""

from course_work.main import create_app
from evaluation.harness import in_force


def test_every_group_of_wiki_wide_settings_of_the_administration_page_is_read_for_a_runs_folder():
    methods: dict[str, set[str]] = {}
    for route in create_app().routes:
        methods.setdefault(route.path, set()).update(getattr(route, "methods", None) or ())

    groups = {path for path, served in methods.items() if path.startswith("/admin/") and {"GET", "PUT"} <= served}

    assert groups == set(in_force.GROUPS.values()) | set(in_force.ONLY_READ.values())
