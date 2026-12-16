#!/usr/bin/env python3
"""Dependency-free tests for fill_tool_subsections.py.

Run with:  python scripts/test_fill_tool_subsections.py
"""

import sys
import tempfile
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_tool_subsections as fts  # noqa: E402

TAB = ("tools", "tools.tsv", "Tools")


def write(path, text):
    path.write_text(textwrap.dedent(text))


MASTER_YML = """\
    id: tools
    title: Community curated tools
    tabs:
    - id: t
      title: T
      content:
      - title_md: alpha
        description_md: desc alpha
      - title_md: beta
        description_md: "beta one\\nbeta two"
      - title_md: "dup title "
        description_md: first occurrence wins
        button_link: http://first
      - title_md: dup title
        description_md: duplicate occurrence
        button_link: http://second
    """

SECTION_YML = """\
    id: lcms
    title: LC/MS data analysis
    tabs:
    - id: overview
      title: Overview
      heading_md: ""
    - id: tools
      title: Tools
      heading_md: Tools
      content:
      - title_md: stale
        description_md: old item that must be gone
    """


def make_env(tmp, master=MASTER_YML, tsv=""):
    sections = tmp / "sections"
    mappings = tmp / "mappings"
    sections.mkdir(parents=True)
    mappings.mkdir()
    write(sections / "_tools.yml", master)
    write(sections / "lcms_section.yml", SECTION_YML)
    (mappings / "tools.tsv").write_text(tsv)
    return sections, mappings


def run(sections, mappings, tab="tools"):
    return fts.fill_tab(
        tab, sections_dir=sections, mapping_dir=mappings, dry_run=False)


def tab_of(path):
    import yaml
    data = yaml.safe_load(path.read_text())
    return next(t for t in data["tabs"] if t["id"] == "tools")


def test_happy_path():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp,
            tsv="name\tsection\tsubsection\n"
                "alpha\tlcms\tstatistics\n"
                "beta\tlcms\tstatistics\n")
        run(sections, mappings)
        tab = tab_of(sections / "lcms_section.yml")
        assert set(tab["content"]) == {"subsections"}
        subs = tab["content"]["subsections"]
        assert [s["id"] for s in subs] == ["statistics"]
        titles = [i["title_md"] for i in subs[0]["content"]]
        assert titles == ["alpha", "beta"], titles
        assert "stale" not in titles, "old flat items must be removed"
        # multiline description preserved with real newline
        beta = next(i for i in subs[0]["content"] if i["title_md"] == "beta")
        assert "beta one\nbeta two" == beta["description_md"]
    print("test_happy_path OK")


def test_extra_fields_and_duplicate_titles():
    """All item fields (button_*) are copied; duplicates keep first link;
    names match regardless of whitespace differences."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp, tsv="name\tsection\tsubsection\n"
                     "dup title\tlcms\tpreprocessing\n")
        run(sections, mappings)
        subs = tab_of(sections / "lcms_section.yml")["content"]["subsections"]
        item = subs[0]["content"][0]
        assert item["button_link"] == "http://first", item
    print("test_extra_fields_and_duplicate_titles OK")


def test_unknown_item_skipped():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp, tsv="name\tsection\tsubsection\n"
                     "ghost\tlcms\tstatistics\n")
        run(sections, mappings)  # warns, does not raise
    print("test_unknown_item_skipped OK")


def test_conflicting_subsection_raises():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp, tsv="name\tsection\tsubsection\n"
                     "alpha\tlcms\tstatistics\n"
                     "alpha\tlcms\tpreprocessing\n")
        try:
            run(sections, mappings)
        except ValueError as e:
            assert "only one subsection" in str(e), str(e)
        else:
            raise AssertionError("expected ValueError for conflicting subsection")
    print("test_conflicting_subsection_raises OK")


def test_unknown_section_raises():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp, tsv="name\tsection\tsubsection\n"
                     "alpha\tdoesnotexist\tstatistics\n")
        try:
            run(sections, mappings)
        except SystemExit as e:
            assert "unknown section ids" in str(e), str(e)
        else:
            raise AssertionError("expected SystemExit for unknown section")
    print("test_unknown_section_raises OK")


def test_multiline_description_kept():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp, tsv="name\tsection\tsubsection\n"
                     "beta\tlcms\tin_silico\n")
        run(sections, mappings)
        text = (sections / "lcms_section.yml").read_text()
        assert "|-" in text, "multiline desc should use literal block scalar"
        subs = tab_of(sections / "lcms_section.yml")["content"]["subsections"]
        got = subs[0]["content"][0]["description_md"]
        assert got == "beta one\nbeta two", repr(got)
    print("test_multiline_description_kept OK")


def test_workflows_tab_created_after_overview():
    """A missing tab is created after overview with the right title."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(tmp)
        write(sections / "_tools.yml", textwrap.dedent("""\
            id: tools
            title: x
            tabs:
            - id: t
              content:
              - title_md: wf one
                description_md: wd
                button_link: http://wf
                button_icon: view
            """))
        fts.TABS["tools"] = ("_tools.yml", "tools.tsv", "Workflows")
        (mappings / "tools.tsv").write_text(
            "name\tsection\tsubsection\nwf one\tlcms\tpreprocessing\n")
        run(sections, mappings)
        import yaml
        data = yaml.safe_load((sections / "lcms_section.yml").read_text())
        ids = [t["id"] for t in data["tabs"]]
        assert ids == ["overview", "tools"], ids
        tab = next(t for t in data["tabs"] if t["id"] == "tools")
        assert tab["title"] == "Workflows"
        item = tab["content"]["subsections"][0]["content"][0]
        assert item["button_link"] == "http://wf"
        assert item["button_icon"] == "view"
    print("test_workflows_tab_created_after_overview OK")


def test_tool_summary_from_curated_tools_tsv():
    """Suite summary from curated_tools.tsv is placed above existing links."""
    fts.TABS["tools"] = ("_tools.yml", "tools.tsv", "Tools")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings = make_env(
            tmp,
            master=textwrap.dedent("""\
                id: tools
                title: Community curated tools
                tabs:
                - id: t
                  title: T
                  content:
                  - title_md: alpha
                    description_md: |-
                      nan
                       (Tool usage: 12)
                      <ul>
                        <li><a href="{{ galaxy_base_url }}/?tool_id=alpha_1">alpha_1</a></li>
                      </ul>
                """),
            tsv="name\tsection\tsubsection\nalpha\tlcms\ttools\n")
        resources = tmp / "resources"
        resources.mkdir()
        (resources / "curated_tools.tsv").write_text(
            "Suite ID\tDescription\tbio.tool ID\tbio.tool name\tbio.tool description\n"
            "alpha\tOverall alpha suite summary\t\t\t\n"
            "beta\t\tbeta\tBeta\tBeta bio.tool summary\n"
            "gamma\t\tother\tOther\tWrong bio.tool summary\n",
            encoding="utf-8",
        )
        run(sections, mappings)
        tab = tab_of(sections / "lcms_section.yml")
        item = tab["content"]["subsections"][0]["content"][0]
        desc = item["description_md"]
        assert desc.startswith("Overall alpha suite summary"), desc
        assert "nan" not in desc, desc
        assert "(Tool usage: 12)" in desc, desc
        assert "alpha_1" in desc, desc

        # Second pass must produce the same result.
        first = (sections / "lcms_section.yml").read_text()
        run(sections, mappings)
        assert (sections / "lcms_section.yml").read_text() == first

        summaries = fts.load_tool_summaries(resources / "curated_tools.tsv")
        assert summaries["alpha"] == "Overall alpha suite summary"
        assert summaries["beta"] == "Beta bio.tool summary"
        assert "gamma" not in summaries
    print("test_tool_summary_from_curated_tools_tsv OK")


def test_tool_summary_replaces_existing_summary_without_duplication():
    items = {
        "beta": [
            {
                "title_md": "beta",
                "description_md": (
                    "Old summary\n (Tool usage: 3)\n"
                    '<ul>\n  <li><a href="x">beta_1</a></li>\n</ul>'
                ),
            }
        ]
    }
    seq = fts.build_subsections_seq(
        items, tool_summaries={"beta": "New beta summary"}
    )
    desc = seq["subsections"][0]["content"][0]["description_md"]
    assert desc.startswith("New beta summary\n (Tool usage: 3)"), desc
    assert "Old summary" not in desc, desc
    assert "beta_1" in desc, desc
    print("test_tool_summary_replaces_existing_summary_without_duplication OK")


def make_embedded_env(tmp):
    sections = tmp / "sections"
    mappings = tmp / "mappings"
    resources = tmp / "resources"
    sections.mkdir(parents=True)
    mappings.mkdir()
    resources.mkdir()
    write(sections / "2_data_analysis.yml", """\
        id: data_analysis
        title: Data Analysis
        tabs:
        - id: lcms
          title: LC-MS
          heading_md: ""
          content:
            tabs:
            - id: overview
              title: Overview
              heading_md: ""
              content:
              - title_md: About LC-MS data analysis
                description_md: "**Placeholder:** LC-MS overview"
        - id: gcms
          title: GC-MS
          heading_md: ""
          content:
            tabs:
            - id: overview
              title: Overview
              heading_md: ""
              content:
              - title_md: About GC-MS data analysis
                description_md: "**Placeholder:** GC-MS overview"
        """)
    write(sections / "_tools.yml", """\
        id: tools
        title: tools
        tabs:
        - id: t
          title: T
          content:
          - title_md: alpha
            description_md: |-
              nan
               (Tool usage: 5)
              <ul><li>alpha_1</li></ul>
          - title_md: beta
            description_md: desc beta
        """)
    write(sections / "_workflows.yml", """\
        id: workflows
        title: workflows
        tabs:
        - id: t
          title: T
          content:
          - title_md: wf one
            description_md: workflow description
            button_link: http://wf
            button_tip: View workflow
            button_icon: view
        """)
    write(sections / "_tutorials.yml", """\
        id: tutorials
        title: tutorials
        tabs:
        - id: t
          title: T
          content:
          - title_md: tut one
            description_md: tutorial description
            button_link: https://training.galaxyproject.org/x
            button_tip: View tutorial
            button_icon: tutorial
        """)
    (mappings / "tools.tsv").write_text(
        "name\tsection\tsubsection\n"
        "alpha\tlcms\tpreprocessing\n"
        "beta\tgcms\tannotation\n"
    )
    (mappings / "workflows.tsv").write_text(
        "name\tsection\tsubsection\nwf one\tlcms\tpreprocessing\n")
    (mappings / "tutorials.tsv").write_text(
        "name\tsection\tsubsection\n"
        "tut one\tlcms\tannotation\n"
        "tut one\tgcms\tannotation\n"
    )
    (resources / "curated_tools.tsv").write_text(
        "Suite ID\tDescription\n"
        "alpha\tAlpha summary\n"
        "beta\tBeta summary\n"
    )
    return sections, mappings, resources


def _nested_tabs_by_id(tab):
    return {t["id"]: t for t in tab["content"]["tabs"]}


def _subsections_by_id(tab):
    return {s["id"]: s for s in tab["content"]["subsections"]}


def test_embedded_tabs_updated_in_place():
    fts.TABS["tools"] = ("_tools.yml", "tools.tsv", "Tools")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings, resources = make_embedded_env(tmp)
        kw = dict(sections_dir=sections, mapping_dir=mappings, dry_run=False,
                  tools_tsv=resources / "curated_tools.tsv")
        fts.fill_tab("tools", **kw)
        data = __import__("yaml").safe_load(
            (sections / "2_data_analysis.yml").read_text())
        assert [t["id"] for t in data["tabs"]] == ["lcms", "gcms"]
        assert [t["title"] for t in data["tabs"]] == ["LC-MS", "GC-MS"]
        lcms_tabs = _nested_tabs_by_id(data["tabs"][0])
        assert list(lcms_tabs) == ["overview", "tools"]
        assert lcms_tabs["overview"]["content"][0]["description_md"] == (
            "**Placeholder:** LC-MS overview")
        lcms_tools = _subsections_by_id(lcms_tabs["tools"])
        assert list(lcms_tools) == ["preprocessing"]
        assert lcms_tools["preprocessing"]["title"] == "Preprocessing"
        desc = lcms_tools["preprocessing"]["content"][0]["description_md"]
        assert desc.startswith("Alpha summary"), desc
        assert "nan" not in desc
        gcms_tabs = _nested_tabs_by_id(data["tabs"][1])
        assert list(gcms_tabs) == ["overview", "tools"]
        gcms_tools = _subsections_by_id(gcms_tabs["tools"])
        assert list(gcms_tools) == ["annotation"]
        assert gcms_tools["annotation"]["content"][0]["title_md"] == "beta"

        # Tutorials and workflows are added/preserved without touching tools,
        # and the nested tab order stays Overview/Tools/Workflows/Tutorials
        # regardless of the order in which the script is run.
        fts.TABS["tutorials"] = (
            "_tutorials.yml", "tutorials.tsv", "Tutorials")
        fts.fill_tab("tutorials", **kw)
        data = __import__("yaml").safe_load(
            (sections / "2_data_analysis.yml").read_text())
        lcms_tabs = _nested_tabs_by_id(data["tabs"][0])
        assert list(lcms_tabs) == ["overview", "tools", "tutorials"]
        lcms_tutorials = _subsections_by_id(lcms_tabs["tutorials"])
        assert lcms_tutorials["annotation"]["content"][0]["button_link"] == (
            "https://training.galaxyproject.org/x")
        fts.TABS["workflows"] = (
            "_workflows.yml", "workflows.tsv", "Workflows")
        fts.fill_tab("workflows", **kw)
        data = __import__("yaml").safe_load(
            (sections / "2_data_analysis.yml").read_text())
        lcms_tabs = _nested_tabs_by_id(data["tabs"][0])
        assert list(lcms_tabs) == [
            "overview", "tools", "workflows", "tutorials"]
        lcms_workflows = _subsections_by_id(lcms_tabs["workflows"])
        assert lcms_workflows["preprocessing"]["content"][0]["button_link"] == (
            "http://wf")
        lcms_tutorials = _subsections_by_id(lcms_tabs["tutorials"])
        assert lcms_tutorials["annotation"]["content"][0]["button_link"] == (
            "https://training.galaxyproject.org/x")
        gcms_tabs = _nested_tabs_by_id(data["tabs"][1])
        assert list(gcms_tabs) == ["overview", "tools", "tutorials"]
        gcms_tutorials = _subsections_by_id(gcms_tabs["tutorials"])
        assert gcms_tutorials["annotation"]["content"][0]["button_link"] == (
            "https://training.galaxyproject.org/x")

        # Re-running one tab is idempotent.
        first = (sections / "2_data_analysis.yml").read_text()
        fts.fill_tab("tools", **kw)
        assert (sections / "2_data_analysis.yml").read_text() == first
        # Restore TABS for the other tests.
        fts.TABS["tools"] = ("_tools.yml", "tools.tsv", "Tools")
        fts.TABS["workflows"] = (
            "_workflows.yml", "workflows.tsv", "Workflows")
        fts.TABS["tutorials"] = (
            "_tutorials.yml", "tutorials.tsv", "Tutorials")
    print("test_embedded_tabs_updated_in_place OK")


def test_embedded_section_overlap_raises():
    fts.TABS["tools"] = ("_tools.yml", "tools.tsv", "Tools")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        sections, mappings, resources = make_embedded_env(tmp)
        # Add a legacy top-level section file with id lcms -> ambiguous.
        write(sections / "lcms_section.yml", """\
            id: lcms
            title: LC/MS data analysis
            tabs:
            - id: overview
              title: Overview
              heading_md: ""
            """)
        try:
            fts.fill_tab(
                "tools", sections_dir=sections, mapping_dir=mappings,
                tools_tsv=resources / "curated_tools.tsv")
        except SystemExit as e:
            assert "both exist as section files and as tab ids" in str(e), str(e)
        else:
            raise AssertionError("expected SystemExit for overlapping ids")
    print("test_embedded_section_overlap_raises OK")


if __name__ == "__main__":
    test_happy_path()
    test_extra_fields_and_duplicate_titles()
    test_unknown_item_skipped()
    test_conflicting_subsection_raises()
    test_unknown_section_raises()
    test_multiline_description_kept()
    test_workflows_tab_created_after_overview()
    test_tool_summary_from_curated_tools_tsv()
    test_tool_summary_replaces_existing_summary_without_duplication()
    test_embedded_tabs_updated_in_place()
    test_embedded_section_overlap_raises()
    print("\nAll tests passed.")
