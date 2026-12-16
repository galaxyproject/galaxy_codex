#!/usr/bin/env python3
"""Tests for update_publications.py using local fixtures (no network access).

Run with:  python scripts/test_update_publications.py
"""

import sys
import tempfile
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_publications as up  # noqa: E402

SECTION_YML = """\
id: data
title: Getting started
tabs:
  # Keep this comment
  - id: data-analysis
    title: Data Analysis
    content: []
"""

ZOTERO_ITEMS = [
    {
        "key": "OLD1",
        "meta": {"parsedDate": "2019-05"},
        "links": {"alternate": {"href": "https://www.zotero.org/groups/1732893/galaxy/items/OLD1"}},
        "data": {
            "itemType": "journalArticle",
            "title": "Older Metabolomics Paper",
            "date": "2019/5",
            "publicationTitle": "Metabolomics Journal",
            "DOI": "10.1000/old",
            "creators": [
                {"creatorType": "author", "firstName": "Ada", "lastName": "Lovelace"}
            ],
        },
    },
    {
        "key": "NEW1",
        "meta": {"parsedDate": "2025-06-01"},
        "links": {"alternate": {"href": "https://www.zotero.org/groups/1732893/galaxy/items/NEW1"}},
        "data": {
            "itemType": "journalArticle",
            "title": "Newer Metabolomics Paper",
            "date": "2025-06-01",
            "publicationTitle": "Journal of Metabolomics",
            "DOI": "",
            "url": "https://example.org/new",
            "creators": [
                {"creatorType": "author", "firstName": "Grace", "lastName": "Hopper"},
                {"creatorType": "editor", "firstName": "Alan", "lastName": "Turing"},
            ],
        },
    },
    {
        "key": "MID1",
        "meta": {"parsedDate": "2021-01-12"},
        "data": {
            "itemType": "bookSection",
            "title": "Middle Metabolomics Chapter",
            "date": "January 12, 2021",
            "bookTitle": "Metabolomics Book",
            "creators": [
                {"creatorType": "author", "name": "A Consortium"}
            ],
        },
    },
    {
        "key": "ATTACH1",
        "meta": {},
        "data": {
            "itemType": "attachment",
            "title": "Attachment PDF",
            "date": "",
        },
    },
]


def write(path, text):
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def test_publications_filtering_sorting_and_items():
    items = up.publications_to_items(ZOTERO_ITEMS)
    assert [item["title_md"] for item in items] == [
        "Newer Metabolomics Paper",
        "Middle Metabolomics Chapter",
        "Older Metabolomics Paper",
    ], items
    assert items[0]["button_link"] == "https://example.org/new"
    assert items[0]["button_tip"] == "View publication"
    assert "Grace Hopper" in items[0]["description_md"]
    assert "Alan Turing" not in items[0]["description_md"]
    assert "Journal of Metabolomics" in items[0]["description_md"]
    assert "button_link" not in items[1]
    assert items[1]["description_md"].endswith("**Date:** 2021-01-12")
    assert items[2]["button_link"] == "https://doi.org/10.1000/old"
    assert "**Authors:** Ada Lovelace" in items[2]["description_md"]
    print("test_publications_filtering_sorting_and_items OK")


def test_update_section_is_idempotent_and_preserves_comments():
    with tempfile.TemporaryDirectory() as d:
        section = Path(d) / "1_data_import_and_preparation.yml"
        write(section, SECTION_YML)
        items = up.publications_to_items(ZOTERO_ITEMS)

        count = up.update_section(section, items=items, dry_run=True)
        assert count == 3
        assert "publications" not in section.read_text(encoding="utf-8")

        up.update_section(section, items=items)
        first = section.read_text(encoding="utf-8")
        assert "# Keep this comment" in first
        up.update_section(section, items=items)
        assert section.read_text(encoding="utf-8") == first

        import yaml

        data = yaml.safe_load(first)
        assert [tab["id"] for tab in data["tabs"]] == [
            "data-analysis",
            up.PUBLICATIONS_TAB_ID,
        ]
        pub = data["tabs"][1]
        assert pub["title"] == "Publications"
        assert len(pub["content"]) == 3
        assert pub["content"][0]["title_md"] == "Newer Metabolomics Paper"
    print("test_update_section_is_idempotent_and_preserves_comments OK")


if __name__ == "__main__":
    test_publications_filtering_sorting_and_items()
    test_update_section_is_idempotent_and_preserves_comments()
    print("\nAll tests passed.")
