from pathlib import Path

from scripts.render_status_page import (
    _inline_markdown,
    _markdown_to_html_lite,
    _parse_junit_summary,
    _read_progress,
    render,
)

JUNIT_XML_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="pytest" tests="{tests}" failures="{failures}"
             errors="{errors}" skipped="{skipped}">
  </testsuite>
</testsuites>
"""


def test_markdown_to_html_lite_joins_wrapped_paragraph_lines() -> None:
    text = "This is one\nparagraph that wraps\nacross three lines."

    html_out = _markdown_to_html_lite(text)

    assert html_out == "<p>This is one paragraph that wraps across three lines.</p>"


def test_markdown_to_html_lite_joins_wrapped_bullet_lines() -> None:
    text = "- first bullet wraps\n  onto a second line\n- second bullet"

    html_out = _markdown_to_html_lite(text)

    assert "<li>first bullet wraps onto a second line</li>" in html_out
    assert "<li>second bullet</li>" in html_out
    assert html_out.count("<li>") == 2
    assert html_out.count("<ul>") == 1


def test_markdown_to_html_lite_renders_headers() -> None:
    html_out = _markdown_to_html_lite("# Title\n\n## Section")

    assert "<h1>Title</h1>" in html_out
    assert "<h2>Section</h2>" in html_out


def test_markdown_to_html_lite_separates_blank_line_paragraphs() -> None:
    html_out = _markdown_to_html_lite("First paragraph.\n\nSecond paragraph.")

    assert html_out == "<p>First paragraph.</p>\n<p>Second paragraph.</p>"


def test_markdown_to_html_lite_escapes_html_special_characters() -> None:
    html_out = _markdown_to_html_lite("price < $3,200 & > 1 bedroom")

    assert "&lt;" in html_out
    assert "&amp;" in html_out
    assert "&gt;" in html_out


def test_inline_markdown_renders_bold_and_code() -> None:
    assert _inline_markdown("**bold**") == "<strong>bold</strong>"
    assert _inline_markdown("`code`") == "<code>code</code>"


def test_parse_junit_summary_counts_correctly(tmp_path: Path) -> None:
    xml_path = tmp_path / "junit.xml"
    xml_path.write_text(
        JUNIT_XML_TEMPLATE.format(tests=141, failures=0, errors=0, skipped=0), encoding="utf-8"
    )

    summary = _parse_junit_summary(xml_path)

    assert summary == "141 passed, 0 failed, 0 errors, 0 skipped (of 141)"


def test_parse_junit_summary_counts_failures_and_skips(tmp_path: Path) -> None:
    xml_path = tmp_path / "junit.xml"
    xml_path.write_text(
        JUNIT_XML_TEMPLATE.format(tests=10, failures=2, errors=1, skipped=1), encoding="utf-8"
    )

    summary = _parse_junit_summary(xml_path)

    assert summary == "6 passed, 2 failed, 1 errors, 1 skipped (of 10)"


def test_parse_junit_summary_missing_file_returns_placeholder(tmp_path: Path) -> None:
    assert _parse_junit_summary(tmp_path / "nonexistent.xml") == "test results unavailable"


def test_parse_junit_summary_malformed_xml_returns_placeholder(tmp_path: Path) -> None:
    xml_path = tmp_path / "junit.xml"
    xml_path.write_text("not valid xml <<<", encoding="utf-8")

    assert _parse_junit_summary(xml_path) == "test results unavailable (malformed report)"


def test_read_progress_missing_file_returns_placeholder(tmp_path: Path) -> None:
    assert _read_progress(tmp_path / "nonexistent.md") == "PROGRESS.md not found."


def test_read_progress_reads_real_file(tmp_path: Path) -> None:
    path = tmp_path / "PROGRESS.md"
    path.write_text("# Hello", encoding="utf-8")

    assert _read_progress(path) == "# Hello"


def test_render_writes_index_html_with_expected_structure(tmp_path: Path) -> None:
    junit_path = tmp_path / "junit.xml"
    junit_path.write_text(
        JUNIT_XML_TEMPLATE.format(tests=5, failures=0, errors=0, skipped=0), encoding="utf-8"
    )
    output_dir = tmp_path / "site"

    render(junit_path, output_dir)

    content = (output_dir / "index.html").read_text(encoding="utf-8")
    assert "<!doctype html>" in content
    assert "5 passed, 0 failed, 0 errors, 0 skipped (of 5)" in content
    assert "nyc-apt-radar" in content
