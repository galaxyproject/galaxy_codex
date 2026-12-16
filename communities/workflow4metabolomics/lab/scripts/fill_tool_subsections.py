#!/usr/bin/env python3
"""Fill section tabs (tools/workflows/tutorials) of lab section files.

Reads a master item list (e.g. sections/_tools.yml) and a classification
table (e.g. mappings/tools.tsv) and rewrites the ``content`` of the given
tab in each section file as a ``subsections`` mapping, grouping the
accordion items per subsection.

Mapping rows normally use the section id (e.g. ``fiams``). If a mapping
section key matches a tab id inside a section instead (e.g. ``lcms`` and
``gcms`` tabs of the ``data_analysis`` section), the script updates the
``subsections`` of that tab in place: overview content is preserved, tool
subsections are replaced on ``--tab tools``, and the workflows/tutorials
subsections are replaced on ``--tab workflows`` / ``--tab tutorials``.

For the ``tools`` tab the overall tool-suite summary is read from the
``Description`` column (falling back to ``bio.tool description``) of the
community ``resources/curated_tools.tsv`` table and prepended to each tool
item, above the usage statistics and individual tool links.

Each mapping row assigns one item (matched by ``title_md`` in the master
file) to one (section, subsection) pair. An item may appear in several
sections but in exactly one subsection per section. Subsections are
rendered in order of first appearance in the mapping file.

Mapping files are TAB-separated with header ``name<TAB>section<TAB>
subsection``; names may contain spaces (e.g. tutorial titles).

Master files may list the same title several times with different links
(e.g. one workflow published on several servers); the first occurrence
is used.

Section files are rewritten with ruamel.yaml so all other content,
comments and formatting styles are preserved.

Usage (from the lab directory):

    python scripts/fill_tool_subsections.py --tab tools      [--dry-run]
    python scripts/fill_tool_subsections.py --tab workflows  [--dry-run]
    python scripts/fill_tool_subsections.py --tab tutorials  [--dry-run]
"""

import argparse
import csv
import re
import sys
from collections import OrderedDict
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

LAB_DIR = Path(__file__).resolve().parent.parent
SECTIONS_DIR = LAB_DIR / "sections"
MAPPING_DIR = LAB_DIR / "mappings"
RESOURCES_DIR = LAB_DIR.parent / "resources"
CURATED_TOOLS_TSV = RESOURCES_DIR / "curated_tools.tsv"

USAGE_MARKER = re.compile(r"\(Tool usage:")

# Files that provide raw tool/workflow/tutorial data rather than page layout.
DATA_PREFIX = "_"

# Tab id -> (master file in sections/, mapping file in mappings/, tab title)
TABS = {
    "tools": ("_tools.yml", "tools.tsv", "Tools"),
    "workflows": ("_workflows.yml", "workflows.tsv", "Workflows"),
    "tutorials": ("_tutorials.yml", "tutorials.tsv", "Tutorials"),
}

# Subsections in an embedded tab that are not part of the tools group.
RESERVED_EMBEDDED_SUBSECTIONS = ("overview", "workflows", "tutorials")


def normalize_name(name):
    """Collapse all whitespace runs to single spaces for name matching.

    Titles in the master files differ only by trailing spaces or
    line-folding (e.g. duplicated across published servers), so both
    master titles and mapping names are compared normalized.
    """
    return re.sub(r"\s+", " ", str(name)).strip()


def load_items(master_file):
    """Return {normalized_title_md: item_dict} from a master file.

    The same title may occur several times with different links (e.g. a
    workflow published on several servers); the first occurrence wins.
    """
    with open(master_file) as fh:
        data = yaml.safe_load(fh)
    items = OrderedDict()
    for tab in data.get("tabs", []):
        for item in tab.get("content") or []:
            title = item.get("title_md")
            if title is None:
                raise ValueError(
                    f"{master_file.name}: tab {tab.get('id')!r} has an item "
                    "without title_md")
            key = normalize_name(title)
            if key in items:
                # Same title on several servers/sources: keep first.
                continue
            items[key] = item
    return items


def _clean_summary(value):
    """Return a single-line summary or an empty string for empty/nan values."""
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    if text.lower() in ("", "nan", "none"):
        return ""
    return text


def normalize_suite_id(name):
    """Normalize a suite ID (or item title) for summary lookup."""
    return normalize_name(name).casefold()


def _normalize_lookup_key(name):
    """Normalize a name for matching bio.tool names against suite IDs."""
    return re.sub(r"[^a-z0-9]", "", str(name).casefold())


def load_tool_summaries(tsv_file):
    """Return {normalized_suite_id: summary} from curated_tools.tsv.

    Uses the ``Description`` column as the overall suite summary, falling
    back to ``bio.tool description`` when ``Description`` is empty and the
    row's bio.tool entry belongs to the same suite.
    """
    tsv_file = Path(tsv_file)
    if not tsv_file.exists():
        print(
            f"warning: curated tools table not found: {tsv_file}; "
            "tool summaries not added",
            file=sys.stderr,
        )
        return {}
    summaries = {}
    with open(tsv_file, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            raw_suite_id = row.get("Suite ID") or ""
            suite_id = normalize_suite_id(raw_suite_id)
            if not suite_id:
                continue
            summary = _clean_summary(row.get("Description"))
            if not summary:
                suite_key = _normalize_lookup_key(raw_suite_id)
                biotool_keys = {
                    _normalize_lookup_key(row.get("bio.tool ID") or ""),
                    _normalize_lookup_key(row.get("bio.tool name") or ""),
                }
                if suite_key in biotool_keys or biotool_keys <= {""}:
                    summary = _clean_summary(row.get("bio.tool description"))
            if summary:
                summaries[suite_id] = summary
    return summaries


def add_tool_summary(description, summary):
    """Place the suite summary at the top of a tool description.

    The usage statistics and individual tool links already present in the
    master description are kept below the summary. Existing summary text
    (including the literal ``nan`` placeholder for empty descriptions) is
    replaced rather than duplicated.
    """
    description = "" if description is None else str(description)
    summary = _clean_summary(summary)
    if not summary:
        # Remove the pandas nan placeholder when a suite has no summary.
        return re.sub(r"^\s*nan(?:\s*\n\s*|\s+|$)", "", description, count=1)

    match = USAGE_MARKER.search(description)
    if match:
        prefix = description[: match.start()]
        if normalize_name(prefix).casefold() == summary.casefold():
            return description
        separator = prefix[len(prefix.rstrip()):] or "\n "
        return f"{summary}{separator}{description[match.start():]}"

    stripped = description.strip()
    if not stripped:
        return summary
    if normalize_name(stripped).casefold() == summary.casefold():
        return stripped
    if normalize_name(stripped).casefold().startswith(summary.casefold() + " "):
        return stripped
    return f"{summary}\n\n{stripped}"


def resolve_tools_tsv(sections_dir, tools_tsv=None):
    """Resolve the curated tools table path for a sections directory."""
    if tools_tsv is not None:
        return Path(tools_tsv)
    sections_dir = Path(sections_dir)
    candidates = [
        sections_dir.parent / "resources" / "curated_tools.tsv",
        sections_dir.parent.parent / "resources" / "curated_tools.tsv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return CURATED_TOOLS_TSV


def load_mapping(items, mapping_file, master_file):
    """Return {section_id: OrderedDict(subsection_id: [item, ...])}.

    Warns about mapping rows whose item is not in the master file and
    errors on an item assigned to several subsections of one section.
    """
    mapping = {}
    items_per_section = {}
    with open(mapping_file) as fh:
        lines = fh.read().splitlines()
    if not lines:
        raise ValueError(f"{mapping_file.name}: file is empty")
    header = lines[0].split("\t")
    required = ["name", "section", "subsection"]
    if header[:3] != required:
        raise ValueError(
            f"{mapping_file.name}: header must be "
            f"{chr(9).join(required)!r}, got {header!r}")
    for lineno, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != 3:
            raise ValueError(
                f"{mapping_file.name} line {lineno}: expected 3 "
                f"TAB-separated columns, got {len(fields)}: {line!r}")
        name, section, subsection = (f.strip() for f in fields)
        name = normalize_name(name)
        if name not in items:
            print(f"warning: line {lineno}: item {name!r} is not in "
                  f"{master_file.name}; row skipped", file=sys.stderr)
            continue
        assigned = items_per_section.setdefault(section, {})
        previous = assigned.get(name)
        if previous and previous != subsection:
            raise ValueError(
                f"{mapping_file.name} line {lineno}: item {name!r} "
                f"assigned to subsections {previous!r} and "
                f"{subsection!r} in section {section!r}; an item may "
                "have only one subsection per section")
        assigned[name] = subsection
        subsections = mapping.setdefault(section, OrderedDict())
        content = subsections.setdefault(subsection, [])
        if items[name] not in content:
            content.append(items[name])
    return mapping


def build_subsection(sub_id, sub_items, title=None, tool_summaries=None):
    """Build one ruamel CommentedMap for a subsection."""
    subsection = CommentedMap()
    subsection["id"] = sub_id
    subsection["title"] = title or sub_id.replace("_", " ").capitalize()
    content_seq = CommentedSeq()
    for item in sub_items:
        item_map = CommentedMap()
        for key, value in item.items():
            if key == "description_md":
                if tool_summaries:
                    suite_id = normalize_suite_id(item.get("title_md", ""))
                    summary = tool_summaries.get(suite_id)
                    value = add_tool_summary(value, summary)
                if isinstance(value, str):
                    value = "\n".join(
                        line.rstrip() for line in value.splitlines())
                if "\n" in str(value):
                    # Keep real line breaks as a literal block scalar
                    # instead of ruamel's quoted one-line dump.
                    value = LiteralScalarString(value)
            item_map[key] = value
        content_seq.append(item_map)
    subsection["content"] = content_seq
    return subsection


def build_subsections_seq(subsections, tool_summaries=None):
    """Build a ruamel CommentedMap for a tab's `content` value."""
    seq = CommentedSeq()
    for sub_id, sub_items in subsections.items():
        seq.append(build_subsection(
            sub_id, sub_items, tool_summaries=tool_summaries))
    wrapper = CommentedMap()
    wrapper["subsections"] = seq
    return wrapper


def update_section(path, subsections, tab_id, tab_title, dry_run,
                   tool_summaries=None):
    """Rewrite one top-level tab's content of one section file."""
    ryaml = YAML()
    ryaml.preserve_quotes = True
    ryaml.width = 1000  # keep long single-line descriptions unwrapped
    with open(path) as fh:
        data = ryaml.load(fh)

    tabs = data.get("tabs")
    if tabs is None:
        tabs = CommentedSeq()
        data["tabs"] = tabs
    tab = next((t for t in tabs if t.get("id") == tab_id), None)
    created = tab is None
    if created:
        tab = CommentedMap()
        tab["id"] = tab_id
        tab["title"] = tab_title
        tab["heading_md"] = ""
        # Insert after the overview tab if there is one, else append.
        insert_at = len(tabs)
        for i, existing in enumerate(tabs):
            if existing.get("id") == "overview":
                insert_at = i + 1
                break
        tabs.insert(insert_at, tab)
    tab["title"] = tab_title

    new_content = build_subsections_seq(subsections, tool_summaries)
    if created:
        note = f"created {tab_id} tab"
    elif "subsections" in (tab.get("content") or {}):
        old_ids = [s.get("id") for s in tab["content"]["subsections"]]
        note = f"overwrote existing subsections {old_ids}"
    else:
        note = "replaced flat item list"

    if dry_run:
        counts = {k: len(v) for k, v in subsections.items()}
        return f"would {note}: {counts}"

    tab["content"] = new_content
    with open(path, "w") as fh:
        ryaml.dump(data, fh)
    return note


def collect_targets(sections_dir):
    """Return section_files and tab_targets maps for a sections directory.

    ``section_files`` maps section ids to files. ``tab_targets`` maps outer
    tab ids (such as the ``lcms`` / ``gcms`` tabs of ``data_analysis``) to
    (file path, parent section id).
    """
    section_files = {}
    tab_targets = {}
    for path in sorted(sections_dir.glob("*.yml")):
        if path.name.startswith(DATA_PREFIX):
            continue
        with open(path) as fh:
            data = yaml.safe_load(fh) or {}
        section_id = data.get("id")
        if not section_id:
            raise ValueError(f"{path.name}: no `id` key")
        if section_id in section_files:
            raise ValueError(
                f"duplicate section id {section_id!r} in "
                f"{section_files[section_id].name} and {path.name}")
        section_files[section_id] = path
        standard_tabs = set(TABS) | {"overview"}
        for tab in data.get("tabs") or []:
            tab_id = tab.get("id")
            if not tab_id or tab_id in standard_tabs:
                continue
            if (tab_id in tab_targets
                    and tab_targets[tab_id][0] != path):
                other_path, other_section = tab_targets[tab_id]
                raise ValueError(
                    f"duplicate tab id {tab_id!r} in section "
                    f"{other_section!r} ({other_path.name}) and "
                    f"{section_id!r} ({path.name})")
            tab_targets[tab_id] = (path, section_id)
    return section_files, tab_targets


def _flatten_subsection_items(subsections):
    items = []
    for sub_items in subsections.values():
        for item in sub_items:
            if item not in items:
                items.append(item)
    return items


def update_embedded_tab(path, parent_section_id, outer_tab_id, kind,
                        subsections, dry_run, tab_title,
                        tool_summaries=None):
    """Update one kind of content inside an outer tab's subsections."""
    ryaml = YAML()
    ryaml.preserve_quotes = True
    ryaml.width = 1000
    with open(path) as fh:
        data = ryaml.load(fh)

    tabs = data.get("tabs") or []
    outer = next(
        (t for t in tabs if t.get("id") == outer_tab_id), None)
    if outer is None:
        raise ValueError(
            f"{path.name}: outer tab {outer_tab_id!r} not found in "
            f"section {parent_section_id!r}")

    content = outer.get("content")
    if not isinstance(content, dict) or "subsections" not in content:
        content = CommentedMap()
        content["subsections"] = CommentedSeq()
        outer["content"] = content
    existing_seq = content.get("subsections") or CommentedSeq()

    overview = None
    existing_tools = []
    workflows = None
    tutorials = None
    for sub in existing_seq:
        sub_id = sub.get("id")
        if sub_id == "overview":
            overview = sub
        elif sub_id == "workflows":
            workflows = sub
        elif sub_id == "tutorials":
            tutorials = sub
        else:
            existing_tools.append(sub)

    if kind == "tools":
        new_tools = []
        for sub_id, sub_items in subsections.items():
            display = sub_id.replace("_", " ").capitalize()
            title = "Tools" if sub_id == "tools" else f"Tools: {display}"
            new_tools.append(build_subsection(
                sub_id, sub_items, title=title,
                tool_summaries=tool_summaries))
        note = f"updated embedded tab {outer_tab_id!r} tools"
    else:
        new_tools = existing_tools
        flat_items = _flatten_subsection_items(subsections)
        new_sub = build_subsection(kind, flat_items, title=tab_title)
        if kind == "workflows":
            workflows = new_sub
        else:
            tutorials = new_sub
        note = f"updated embedded tab {outer_tab_id!r} {kind}"

    if dry_run:
        counts = {k: len(v) for k, v in subsections.items()}
        return f"would {note}: {counts}"

    new_seq = CommentedSeq()
    if overview is not None:
        new_seq.append(overview)
    for sub in new_tools:
        new_seq.append(sub)
    if workflows is not None:
        new_seq.append(workflows)
    if tutorials is not None:
        new_seq.append(tutorials)
    content["subsections"] = new_seq

    with open(path, "w") as fh:
        ryaml.dump(data, fh)
    return note


def fill_tab(tab_id, sections_dir=SECTIONS_DIR, mapping_dir=MAPPING_DIR,
             dry_run=False, tools_tsv=None):
    """Classify items of one kind and fill the tab of every mapped section."""
    master_name, mapping_name, tab_title = TABS[tab_id]
    master_file = sections_dir / master_name
    mapping_file = mapping_dir / mapping_name
    if not master_file.exists():
        raise SystemExit(f"error: master file not found: {master_file}")
    if not mapping_file.exists():
        print(f"{mapping_file.name}: no mapping file, skipping")
        return

    tool_summaries = {}
    if tab_id == "tools":
        tool_summaries = load_tool_summaries(
            resolve_tools_tsv(sections_dir, tools_tsv)
        )

    items = load_items(master_file)
    mapping = load_mapping(items, mapping_file, master_file)
    section_files, tab_targets = collect_targets(sections_dir)

    overlap = sorted(set(mapping) & set(section_files) & set(tab_targets))
    if overlap:
        raise SystemExit(
            "error: mapping section ids both exist as section files and "
            "as tab ids: " + ", ".join(overlap))

    unknown_sections = sorted(
        set(mapping) - set(section_files) - set(tab_targets))
    if unknown_sections:
        raise SystemExit(
            "error: mapping references unknown section ids: "
            + ", ".join(unknown_sections))

    used_parents = set()
    for section_id, subsections in mapping.items():
        if section_id in section_files:
            path = section_files[section_id]
            status = update_section(
                path, subsections, tab_id, tab_title,
                dry_run, tool_summaries=tool_summaries)
            print(f"{path.name}: {status}")
        else:
            path, parent_id = tab_targets[section_id]
            used_parents.add(parent_id)
            status = update_embedded_tab(
                path, parent_id, section_id, tab_id, subsections,
                dry_run, tab_title, tool_summaries=tool_summaries)
            print(f"{path.name}: {status}")

    skipped = sorted(set(section_files) - set(mapping) - used_parents)
    for section_id in skipped:
        print(f"{section_files[section_id].name}: no mapping rows, untouched")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tab", required=True, choices=sorted(TABS),
                        help="which tab kind to fill")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would change without writing")
    parser.add_argument("--sections-dir", type=Path, default=SECTIONS_DIR)
    parser.add_argument("--mapping-dir", type=Path, default=MAPPING_DIR)
    parser.add_argument(
        "--tools-tsv",
        type=Path,
        default=None,
        help="curated tools TSV with suite summaries "
             f"(default: {CURATED_TOOLS_TSV})",
    )
    args = parser.parse_args()
    fill_tab(
        args.tab,
        sections_dir=args.sections_dir,
        mapping_dir=args.mapping_dir,
        dry_run=args.dry_run,
        tools_tsv=args.tools_tsv,
    )


if __name__ == "__main__":
    main()
