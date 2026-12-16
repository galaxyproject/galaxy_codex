#!/usr/bin/env python3
"""Tests for update_events.py using local fixtures (no network access).

Run with:  python scripts/test_update_events.py
"""

import sys
import tempfile
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_events as ue  # noqa: E402


GTN_EVENT = """\
---
layout: event
title: W4M Training 2027
description: |
  Analyze your own data with Workflow4Metabolomics.
date_start: 2027-04-05
date_end: 2027-04-30
mode: onsite
tags:
  - metabolomics
location:
  name: Rennes
  city: Rennes
  country: France
registration:
  deadline: 2027-01-08
---
Body text.
"""

GTN_EXTERNAL_EVENT = """\
---
layout: event-external
external: https://example.org/event
title: External Metabolomics Event
description: An external event.
date_start: 2026-01-10
tags:
  - Metabolomics
---
Body text.
"""

GTN_OTHER_EVENT = """\
---
layout: event
title: Unrelated Event
description: Should not be included.
date_start: 2026-02-01
tags:
  - proteomics
---
Body text.
"""

W4M_CSV = """\
Year,Type,Title,Authors,Congres,Link
2020,Poster,Old poster,Alice,Analytics,https://example.org/old
2026,Talk,New talk,Bob  ,   RFMF ,
"""

SECTION_YML = """\
id: community
title: Community
tabs:
  # Keep this comment
  - id: participate
    title: Participate
    content: []
"""


def write(path, text):
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def test_gtn_events_filtering_and_items():
    with tempfile.TemporaryDirectory() as d:
        events_dir = Path(d)
        write(events_dir / "2027-04-05-w4m-training-2027.md", GTN_EVENT)
        write(events_dir / "2026-01-10-external.md", GTN_EXTERNAL_EVENT)
        write(events_dir / "2026-02-01-other.md", GTN_OTHER_EVENT)
        events = ue.load_gtn_events(events_dir=events_dir)
        assert len(events) == 2, [e["filename"] for e in events]
        items = ue.gtn_events_to_items(events)
        # Newest first
        assert items[0]["title_md"] == "W4M Training 2027", items
        assert items[1]["title_md"] == "External Metabolomics Event", items
        assert "2027-04-05" in items[0]["description_md"]
        assert "Rennes, France" in items[0]["description_md"]
        assert "2027-01-08" in items[0]["description_md"]
        assert (
            items[0]["button_link"]
            == "https://training.galaxyproject.org/training-material/events/2027-04-05-w4m-training-2027.html"
        )
        assert items[1]["button_link"] == "https://example.org/event"
    print("test_gtn_events_filtering_and_items OK")


def test_w4m_rows_items():
    with tempfile.TemporaryDirectory() as d:
        csv_path = Path(d) / "events.csv"
        csv_path.write_text(W4M_CSV, encoding="utf-8")
        rows = ue.load_w4m_rows(csv_path=csv_path)
        items = ue.w4m_rows_to_items(rows)
        assert [item["title_md"] for item in items] == ["New talk", "Old poster"]
        assert items[0]["description_md"].endswith("**Authors:** Bob")
        assert "button_link" not in items[0]
        assert items[1]["button_link"] == "https://example.org/old"
    print("test_w4m_rows_items OK")


def test_update_section_is_idempotent_and_preserves_comments():
    with tempfile.TemporaryDirectory() as d:
        section = Path(d) / "4_community.yml"
        write(section, SECTION_YML)
        w4m_items = [{"title_md": "Talk", "description_md": "Line 1\nLine 2"}]
        gtn_items = [{"title_md": "GTN", "description_md": "Event"}]

        counts = ue.update_section(section, w4m_items, gtn_items, dry_run=True)
        assert counts == {ue.W4M_TAB_ID: 1, ue.GTN_TAB_ID: 1}
        assert "w4m-events" not in section.read_text(encoding="utf-8")

        ue.update_section(section, w4m_items, gtn_items)
        first = section.read_text(encoding="utf-8")
        assert "# Keep this comment" in first
        ue.update_section(section, w4m_items, gtn_items)
        assert section.read_text(encoding="utf-8") == first

        import yaml

        data = yaml.safe_load(first)
        assert [tab["id"] for tab in data["tabs"]] == [
            "participate",
            ue.W4M_TAB_ID,
            ue.GTN_TAB_ID,
        ]
        assert data["tabs"][1]["content"][0]["description_md"] == "Line 1\nLine 2"
    print("test_update_section_is_idempotent_and_preserves_comments OK")


if __name__ == "__main__":
    test_gtn_events_filtering_and_items()
    test_w4m_rows_items()
    test_update_section_is_idempotent_and_preserves_comments()
    print("\nAll tests passed.")
