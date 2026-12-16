#!/usr/bin/env python3
"""Update the Workflow4Metabolomics community events tabs.

Fetches events from two sources and rewrites the ``w4m-events`` and
``gtn-events`` tabs of the community section file:

* talks, posters, and events from the Workflow4Metabolomics website CSV
  (``ressources/W4M_Events_Talks.csv`` in workflow4metabolomics/website);
* events from the Galaxy Training Network ``events/`` directory on GitHub
  whose front matter tags include ``metabolomics``.

The section file is rewritten with ruamel.yaml so comments, other tabs, and
formatting are preserved. Existing event tabs are replaced in place; missing
tabs are appended.

Usage (from anywhere):

    python scripts/update_events.py
    python scripts/update_events.py --dry-run
    python scripts/update_events.py --gtn-events-dir /path/to/events --w4m-csv events.csv
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

LAB_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SECTION = LAB_DIR / "sections" / "7_community.yml"

GTN_EVENTS_API_URL = (
    "https://api.github.com/repos/galaxyproject/training-material/contents/events"
)
GTN_EVENT_PAGE_URL = (
    "https://training.galaxyproject.org/training-material/events/{stem}.html"
)
GTN_EVENT_TAG = "metabolomics"

W4M_EVENTS_CSV_URL = (
    "https://raw.githubusercontent.com/workflow4metabolomics/website/main/"
    "ressources/W4M_Events_Talks.csv"
)

W4M_TAB_ID = "w4m-events"
W4M_TAB_TITLE = "Workflow4Metabolomics events"
W4M_TAB_HEADING = (
    "Talks, posters, and events listed on the "
    "[Workflow4Metabolomics website](https://workflow4metabolomics.org/). "
    "This list is updated automatically."
)

GTN_TAB_ID = "gtn-events"
GTN_TAB_TITLE = "GTN metabolomics events"
GTN_TAB_HEADING = (
    "Events tagged with `metabolomics` on the "
    "[Galaxy Training Network](https://training.galaxyproject.org/training-material/events/). "
    "This list is updated automatically."
)

USER_AGENT = "galaxy-codex-w4m-events-updater"


def clean_text(value):
    """Return a whitespace-normalized single-line string."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def fetch_bytes(url, github_token=None, timeout=60):
    """Fetch a URL and return its bytes."""
    headers = {"User-Agent": USER_AGENT}
    if github_token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {github_token}"
        headers["Accept"] = "application/vnd.github+json"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def parse_front_matter(text):
    """Split a markdown file into (front_matter_dict, body)."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            front_matter = yaml.safe_load("\n".join(lines[1:index])) or {}
            body = "\n".join(lines[index + 1 :])
            return front_matter, body
    return None, text


def has_metabolomics_tag(data):
    """Return True if an event's tags include the metabolomics tag."""
    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    return any(str(tag).strip().lower() == GTN_EVENT_TAG for tag in tags)


def load_gtn_events(events_dir=None, github_token=None, events_api_url=GTN_EVENTS_API_URL):
    """Load GTN event markdown files and return metabolomics events.

    If ``events_dir`` is given, markdown files are read from that local
    directory instead of the GitHub contents API.
    """
    events = []
    if events_dir is not None:
        files = sorted(Path(events_dir).glob("*.md"))
        sources = [(path.name, path.read_text(encoding="utf-8")) for path in files]
    else:
        listing = json.loads(
            fetch_bytes(events_api_url, github_token=github_token).decode("utf-8")
        )
        sources = []
        for entry in listing:
            if entry.get("type") != "file" or not entry.get("name", "").endswith(".md"):
                continue
            raw = fetch_bytes(
                entry["download_url"], github_token=github_token
            ).decode("utf-8")
            sources.append((entry["name"], raw))

    for filename, raw in sources:
        data, body = parse_front_matter(raw)
        if not isinstance(data, dict):
            print(
                f"warning: {filename}: no YAML front matter found; skipped",
                file=sys.stderr,
            )
            continue
        if not has_metabolomics_tag(data):
            continue
        events.append(
            {
                "filename": filename,
                "data": data,
                "body": body,
            }
        )
    return events


def format_date_range(start, end):
    """Format an event date range."""
    start = str(start).strip() if start else ""
    end = str(end).strip() if end else ""
    if start and end and start != end:
        return f"{start} – {end}"
    return start or end


def format_gtn_location(location):
    """Format GTN location front matter as a short string."""
    if isinstance(location, str):
        return clean_text(location)
    if not isinstance(location, dict):
        return ""
    parts = []
    for key in ("name", "city", "country"):
        value = clean_text(location.get(key))
        if value and value.lower() not in {part.lower() for part in parts}:
            parts.append(value)
    return ", ".join(parts)


def build_gtn_item(event):
    """Build a lab tab item from a GTN event record."""
    data = event["data"]
    filename = event["filename"]
    stem = Path(filename).stem
    title = clean_text(data.get("title")) or stem

    metadata = []
    date_range = format_date_range(data.get("date_start"), data.get("date_end"))
    if date_range:
        metadata.append(f"- **Date:** {date_range}")
    location = format_gtn_location(data.get("location"))
    if location:
        metadata.append(f"- **Location:** {location}")
    mode = clean_text(data.get("mode"))
    if mode:
        metadata.append(f"- **Mode:** {mode}")
    registration = data.get("registration")
    if isinstance(registration, dict):
        deadline = clean_text(registration.get("deadline"))
        if deadline:
            metadata.append(f"- **Registration deadline:** {deadline}")

    description = str(data.get("description") or "").replace("\r\n", "\n")
    description = description.replace("\r", "\n").strip()
    parts = []
    if metadata:
        parts.append("\n".join(metadata))
    if description:
        parts.append(description)
    description_md = "\n\n".join(parts) or "Event on the Galaxy Training Network."

    external = clean_text(data.get("external"))
    if data.get("layout") == "event-external" and external:
        link = external
    else:
        link = GTN_EVENT_PAGE_URL.format(stem=stem)

    item = {
        "title_md": title,
        "description_md": description_md,
        "button_link": link,
        "button_tip": "View event",
        "button_icon": "view",
    }
    return item


def gtn_events_to_items(events):
    """Convert GTN event records to sorted lab tab items (newest first)."""

    def sort_key(event):
        data = event["data"]
        return (
            str(data.get("date_start") or ""),
            event["filename"],
        )

    sorted_events = sorted(events, key=sort_key, reverse=True)
    return [build_gtn_item(event) for event in sorted_events]


def load_w4m_rows(csv_path=None, csv_url=W4M_EVENTS_CSV_URL):
    """Load rows from the W4M events CSV, either locally or from GitHub."""
    if csv_path is not None:
        text = Path(csv_path).read_text(encoding="utf-8-sig")
    else:
        text = fetch_bytes(csv_url).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for raw_row in reader:
        row = {
            (key or "").strip(): (value or "").strip()
            for key, value in raw_row.items()
        }
        if not row:
            continue
        rows.append(row)
    return rows


def year_sort_key(row):
    """Extract a numeric year for sorting W4M rows."""
    match = re.search(r"\d{4}", row.get("Year", ""))
    return int(match.group()) if match else 0


def build_w4m_item(row):
    """Build a lab tab item from a W4M events CSV row."""
    title = clean_text(row.get("Title")) or "Untitled Workflow4Metabolomics event"
    metadata = []
    year = clean_text(row.get("Year"))
    if year:
        metadata.append(f"- **Year:** {year}")
    event_type = clean_text(row.get("Type"))
    if event_type:
        metadata.append(f"- **Type:** {event_type}")
    venue = clean_text(row.get("Congres") or row.get("Congress"))
    if venue:
        metadata.append(f"- **Conference / venue:** {venue}")

    parts = []
    if metadata:
        parts.append("\n".join(metadata))
    authors = clean_text(row.get("Authors"))
    if authors:
        parts.append(f"**Authors:** {authors}")

    item = {
        "title_md": title,
        "description_md": "\n\n".join(parts) or "Workflow4Metabolomics event.",
    }
    link = clean_text(row.get("Link"))
    if link:
        item["button_link"] = link
        item["button_tip"] = "View event"
        item["button_icon"] = "view"
    return item


def w4m_rows_to_items(rows):
    """Convert W4M CSV rows to sorted lab tab items (newest first)."""
    sorted_rows = sorted(rows, key=year_sort_key, reverse=True)
    return [
        build_w4m_item(row)
        for row in sorted_rows
        if clean_text(row.get("Title"))
    ]


def build_content(items):
    """Build a ruamel CommentedSeq of tab items."""
    content = CommentedSeq()
    for item in items:
        item_map = CommentedMap()
        for key, value in item.items():
            if key in ("title_md", "description_md") and "\n" in str(value):
                value = LiteralScalarString(str(value))
            item_map[key] = value
        content.append(item_map)
    return content


def upsert_tab(data, tab_id, title, heading_md, items):
    """Create or replace one tab of a section mapping."""
    tabs = data.get("tabs")
    if tabs is None:
        tabs = CommentedSeq()
        data["tabs"] = tabs

    tab = next((existing for existing in tabs if existing.get("id") == tab_id), None)
    if tab is None:
        tab = CommentedMap()
        tab["id"] = tab_id
        tabs.append(tab)

    tab["title"] = title
    tab["heading_md"] = heading_md
    tab["content"] = build_content(items)


def update_section(
    section_path=DEFAULT_SECTION,
    w4m_items=None,
    gtn_items=None,
    dry_run=False,
):
    """Update the events tabs in the W4M community section YAML file."""
    section_path = Path(section_path)
    ryaml = YAML()
    ryaml.preserve_quotes = True
    ryaml.width = 1000
    ryaml.indent(mapping=2, sequence=4, offset=2)
    with section_path.open(encoding="utf-8") as handle:
        data = ryaml.load(handle)

    if data is None:
        raise ValueError(f"{section_path}: file is empty")

    upsert_tab(data, W4M_TAB_ID, W4M_TAB_TITLE, W4M_TAB_HEADING, w4m_items or [])
    upsert_tab(data, GTN_TAB_ID, GTN_TAB_TITLE, GTN_TAB_HEADING, gtn_items or [])

    if dry_run:
        return {
            W4M_TAB_ID: len(w4m_items or []),
            GTN_TAB_ID: len(gtn_items or []),
        }

    with section_path.open("w", encoding="utf-8") as handle:
        ryaml.dump(data, handle)

    return {
        W4M_TAB_ID: len(w4m_items or []),
        GTN_TAB_ID: len(gtn_items or []),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--section",
        type=Path,
        default=DEFAULT_SECTION,
        help=f"section YAML to update (default: {DEFAULT_SECTION})",
    )
    parser.add_argument(
        "--gtn-events-dir",
        type=Path,
        default=None,
        help="local checkout of galaxyproject/training-material/events",
    )
    parser.add_argument(
        "--w4m-csv",
        type=Path,
        default=None,
        help="local copy of W4M_Events_Talks.csv",
    )
    parser.add_argument(
        "--github-token",
        default=os.environ.get("GITHUB_TOKEN"),
        help="GitHub token for the GTN contents API (default: $GITHUB_TOKEN)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would be written without modifying the section file",
    )
    args = parser.parse_args(argv)

    gtn_events = load_gtn_events(
        events_dir=args.gtn_events_dir,
        github_token=args.github_token,
    )
    gtn_items = gtn_events_to_items(gtn_events)

    w4m_rows = load_w4m_rows(csv_path=args.w4m_csv)
    w4m_items = w4m_rows_to_items(w4m_rows)

    counts = update_section(
        section_path=args.section,
        w4m_items=w4m_items,
        gtn_items=gtn_items,
        dry_run=args.dry_run,
    )
    action = "would update" if args.dry_run else "updated"
    print(
        f"{action} {args.section}: "
        f"{counts[W4M_TAB_ID]} W4M events, {counts[GTN_TAB_ID]} GTN events"
    )


if __name__ == "__main__":
    main()
