from pathlib import Path

from confluence_to_markdown.confluence.client import ConfluenceClient
from confluence_to_markdown.confluence.urls import parse_root_url
from confluence_to_markdown.models import OUTCOME_EXCLUDED, Page
from confluence_to_markdown.selection.filters import build_decisions
from confluence_to_markdown.selection.hierarchy import build_hierarchy

from .fakes import FOLDER_URL, URL
from .test_confluence_client import AUTH, SITE, FakeResponse, FakeSession


def item(iid, parent, depth, typ="page", title=None):
    return {
        "id": iid,
        "title": title or iid,
        "type": typ,
        "parentId": parent,
        "depth": depth,
    }


def node(pid, title, parent, depth=1, typ="page", pos=None):
    return Page(pid, title, parent, depth, pos, content_type=typ)


class TestApi:
    def test_keeps_folders(self):
        resp = FakeResponse(
            json_data={"results": [item("f1", "100", 1, "folder"), item("p1", "f1", 2)]}
        )
        client = ConfluenceClient(SITE, AUTH, session=FakeSession([resp]))
        pages = client.get_descendant_pages("100")
        assert [(p.id, p.content_type) for p in pages] == [
            ("f1", "folder"),
            ("p1", "page"),
        ]
        assert pages[0].is_folder and not pages[1].is_folder

    def test_folder_at_depth_cap_uses_folders_endpoint(self):
        first = FakeResponse(
            json_data={
                "results": [
                    item("d1", "100", 1),
                    item("d2", "d1", 2),
                    item("d3", "d2", 3),
                    item("d4", "d3", 4),
                    item("f5", "d4", 5, "folder"),
                ]
            }
        )
        second = FakeResponse(json_data={"results": [item("d6", "f5", 1)]})
        session = FakeSession([first, second])
        client = ConfluenceClient(SITE, AUTH, session=session)
        pages = client.get_descendant_pages("100")
        assert pages[-1].id == "d6" and pages[-1].depth == 6
        assert session.calls[1][0].endswith("/wiki/api/v2/folders/f5/descendants")

    def test_ignores_other_types(self):
        resp = FakeResponse(json_data={"results": [item("w", "100", 1, "whiteboard")]})
        client = ConfluenceClient(SITE, AUTH, session=FakeSession([resp]))
        assert client.get_descendant_pages("100") == []


class TestHierarchyAndFilters:
    root = node("100", "Acme Docs", None, 0)

    def test_children_nest_under_folder(self):
        folder = node("f", "Archive", "100", typ="folder")
        child = node("p", "Old page", "f", 2)
        placed = build_hierarchy(self.root, [folder, child], Path("out"))
        assert placed["p"].parent_dir == Path("out/Acme Docs/Archive")

    def test_page_and_folder_name_collision(self):
        page = node("1", "Dup", "100", pos=0)
        folder = node("2", "Dup", "100", typ="folder", pos=1)
        placed = build_hierarchy(self.root, [page, folder], Path("out"))
        assert placed["1"].base_name != placed["2"].base_name

    def test_exclude_folder_prunes_subtree(self):
        folder = node("f", "Archive", "100", typ="folder")
        child = node("p", "Old page", "f", 2)
        other = node("o", "Keep", "100")
        decisions = build_decisions([folder, child, other], [], ["archive"])
        assert decisions["f"].outcome == OUTCOME_EXCLUDED
        assert decisions["p"].outcome == OUTCOME_EXCLUDED
        assert decisions["o"].selected


def test_parse_folder_url():
    assert parse_root_url(FOLDER_URL) == ("https://x.atlassian.net", "900", "folder")
    assert parse_root_url(URL)[2] == "page"
