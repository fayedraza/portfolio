"""Change detection: git diff entries -> ChangeSet (portfolio_sync.changes)."""
from __future__ import annotations

from portfolio_sync.changes import ChangeSet, diff_changeset, full_changeset, offline_changes
from portfolio_sync.content import Content
from samples import (
    ABOUT_MD, PROJECT_PATH, career_entry, career_yaml, make_content, project_md,
)

CAREER_PATH = "content/career.yaml"


def no_old(_path):
    return None


def old_files(mapping: dict[str, str]):
    return mapping.get


def test_full_changeset_includes_everything():
    content = make_content([(PROJECT_PATH, project_md())], career=career_yaml([career_entry()]), about=ABOUT_MD)

    cs = full_changeset(content)

    assert cs.full and cs.about
    assert [p.key for p in cs.projects] == ["movie-idea-generator"]
    assert [c.key for c in cs.career] == ["acme-intern-2022"]
    assert not cs.is_empty()


def test_full_changeset_without_about():
    assert full_changeset(Content()).about is False


def test_about_modified():
    cs = diff_changeset(make_content(about=ABOUT_MD), [("M", "content/about.md")], no_old)
    assert cs.about is True


def test_about_deleted_is_left_alone_with_note():
    cs = diff_changeset(Content(), [("D", "content/about.md")], no_old)
    assert cs.about is False
    assert cs.is_empty()
    assert any("about section is left" in n for n in cs.notes)


def test_modified_and_added_projects_are_included():
    other = "content/projects/other.md"
    content = make_content([(PROJECT_PATH, project_md()), (other, project_md(key="other"))])

    cs = diff_changeset(content, [("M", PROJECT_PATH), ("A", other)], no_old)

    assert sorted(p.key for p in cs.projects) == ["movie-idea-generator", "other"]
    assert cs.removed_projects == []


def test_deleted_project_is_archived_by_old_key():
    old = {"content/projects/gone.md": project_md(key="gone")}

    cs = diff_changeset(Content(), [("D", "content/projects/gone.md")], old_files(old))

    assert [p.key for p in cs.removed_projects] == ["gone"]


def test_renamed_file_with_same_key_is_updated_not_archived():
    new_path = "content/projects/renamed.md"
    content = make_content([(new_path, project_md())])
    old = {PROJECT_PATH: project_md()}

    cs = diff_changeset(content, [("D", PROJECT_PATH), ("A", new_path)], old_files(old))

    assert [p.key for p in cs.projects] == ["movie-idea-generator"]
    assert cs.removed_projects == []
    assert any("lives on in another file" in n for n in cs.notes)


def test_deleted_project_with_unreadable_old_version_is_not_archived():
    cs = diff_changeset(Content(), [("D", PROJECT_PATH)], no_old)
    assert cs.removed_projects == []
    assert any("could not be read" in n for n in cs.notes)


def test_deleted_project_with_invalid_old_version_is_not_archived():
    cs = diff_changeset(Content(), [("D", PROJECT_PATH)], old_files({PROJECT_PATH: "garbage"}))
    assert cs.removed_projects == []
    assert any("old version unreadable" in n for n in cs.notes)


def test_template_and_unknown_content_files_are_ignored():
    cs = diff_changeset(
        Content(),
        [("M", "content/projects/_template.md"), ("A", "content/notes.txt")],
        no_old,
    )
    assert cs.is_empty()
    assert len(cs.notes) == 2


def test_career_diff_by_entry():
    old = career_yaml([
        career_entry(key="acme-intern"),
        career_entry(key="old-role"),
        career_entry(key="steady-role"),
    ])
    new = career_yaml([
        career_entry(key="acme-intern", highlights="Built more things."),
        career_entry(key="steady-role"),
        career_entry(key="new-role"),
    ])

    cs = diff_changeset(make_content(career=new), [("M", CAREER_PATH)], old_files({CAREER_PATH: old}))

    assert [c.key for c in cs.career] == ["acme-intern", "new-role"]
    assert [c.key for c in cs.removed_career] == ["old-role"]


def test_deleted_career_file_archives_every_entry():
    old = career_yaml([career_entry(key="a-job"), career_entry(key="b-job")])

    cs = diff_changeset(Content(), [("D", CAREER_PATH)], old_files({CAREER_PATH: old}))

    assert [c.key for c in cs.removed_career] == ["a-job", "b-job"]
    assert any("will be archived" in n for n in cs.notes)


def test_unreadable_old_career_treats_everything_as_changed():
    new = career_yaml([career_entry(key="a-job"), career_entry(key="b-job")])

    cs = diff_changeset(make_content(career=new), [("M", CAREER_PATH)], old_files({CAREER_PATH: "- [bad"}))

    assert [c.key for c in cs.career] == ["a-job", "b-job"]
    assert any("unreadable" in n for n in cs.notes)


def test_config_change_only_adds_a_note():
    cs = diff_changeset(Content(), [("M", "config/notion.yaml")], no_old)
    assert cs.is_empty()
    assert any("full reconcile" in n for n in cs.notes)


def test_offline_changes_lists_planned_entities():
    content = make_content([(PROJECT_PATH, project_md())], about=ABOUT_MD)
    gone = make_content([("content/projects/gone.md", project_md(key="gone"))]).projects["gone"]
    cs = ChangeSet(full=True, about=True, projects=list(content.projects.values()), removed_projects=[gone])

    planned = [(c.entity, c.action) for c in offline_changes(cs)]

    assert planned == [
        ("about", "planned"),
        ("project:movie-idea-generator", "create or update"),
        ("project:gone", "archive"),
        ("orphans", "planned"),
    ]
