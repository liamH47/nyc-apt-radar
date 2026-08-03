"""Renders a static status page (<output-dir>/index.html) for GitHub Pages
from PROGRESS.md, the test run's JUnit XML report, and recent git log.

Deliberately stdlib-only, with no external Markdown/templating library: this
runs unattended in CI for a two-week stretch with no one around to fix a
broken dependency, so every input degrades to a placeholder string on
failure rather than crashing the page build.

Usage: python scripts/render_status_page.py <junit-xml-path> <output-dir>
"""

import html
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROGRESS_MD_PATH = REPO_ROOT / "PROGRESS.md"


def _read_progress(path: Path = PROGRESS_MD_PATH) -> str:
    if not path.exists():
        return "PROGRESS.md not found."
    return path.read_text(encoding="utf-8")


def _parse_junit_summary(junit_xml_path: Path) -> str:
    """A short human string like "141 passed, 0 failed, 0 errors, 0 skipped
    (of 141)" from a pytest --junitxml report."""
    if not junit_xml_path.exists():
        return "test results unavailable"
    try:
        root = ET.parse(junit_xml_path).getroot()
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        if suite is None:
            return "test results unavailable"
        total = int(suite.get("tests", 0))
        failures = int(suite.get("failures", 0))
        errors = int(suite.get("errors", 0))
        skipped = int(suite.get("skipped", 0))
        passed = total - failures - errors - skipped
        return (
            f"{passed} passed, {failures} failed, {errors} errors, {skipped} skipped (of {total})"
        )
    except ET.ParseError:
        return "test results unavailable (malformed report)"


def _recent_commits(count: int = 8) -> list[str]:
    try:
        result = subprocess.run(
            ["git", "log", f"-{count}", "--pretty=format:%h %s"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return [line for line in result.stdout.splitlines() if line.strip()]
    except (subprocess.SubprocessError, OSError):
        return []


def _inline_markdown(text: str) -> str:
    escaped = html.escape(text)
    for marker, tag in (("**", "strong"), ("`", "code")):
        parts = escaped.split(marker)
        escaped = "".join(
            f"<{tag}>{part}</{tag}>" if i % 2 == 1 else part for i, part in enumerate(parts)
        )
    return escaped


def _markdown_to_html_lite(text: str) -> str:
    """Not a full Markdown parser (avoids a new dependency for something
    that runs unattended) -- handles just the subset PROGRESS.md actually
    uses: #/## headers, "- " bullets (including wrapped continuation lines,
    the normal case for hand-written prose), blank-line paragraph breaks
    (also joining wrapped lines), and inline **bold**/`code`. Everything
    else renders as an escaped plain paragraph rather than being dropped.
    No markdown links or multi-line emphasis spans -- not worth the added
    parsing complexity for a status page; write PROGRESS.md without them."""
    out: list[str] = []
    in_list = False
    paragraph_lines: list[str] = []
    list_item_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            out.append(f"<p>{_inline_markdown(' '.join(paragraph_lines))}</p>")
            paragraph_lines.clear()

    def flush_list_item() -> None:
        if list_item_lines:
            out.append(f"<li>{_inline_markdown(' '.join(list_item_lines))}</li>")
            list_item_lines.clear()

    def close_list() -> None:
        nonlocal in_list
        flush_list_item()
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            flush_paragraph()
            close_list()
        elif stripped.startswith("## "):
            flush_paragraph()
            close_list()
            out.append(f"<h2>{_inline_markdown(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            flush_paragraph()
            close_list()
            out.append(f"<h1>{_inline_markdown(stripped[2:])}</h1>")
        elif stripped.startswith("- "):
            flush_paragraph()
            flush_list_item()
            if not in_list:
                out.append("<ul>")
                in_list = True
            list_item_lines.append(stripped[2:])
        elif in_list:
            list_item_lines.append(stripped)
        else:
            paragraph_lines.append(stripped)

    flush_paragraph()
    close_list()
    return "\n".join(out)


_CSS = """
  :root { color-scheme: light dark; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    max-width: 46rem; margin: 0 auto; padding: 2rem 1.25rem 4rem;
    line-height: 1.55; color: #1a1a1a; background: #fafafa;
  }
  header { margin-bottom: 2rem; }
  h1 { margin-bottom: 0.25rem; }
  .subtitle { color: #666; margin-top: 0; }
  .card {
    background: #fff; border: 1px solid #e0e0e0; border-radius: 8px;
    padding: 1.25rem 1.5rem; margin-bottom: 1.25rem;
  }
  .card h2 { margin-top: 0; }
  .test-summary { font-family: ui-monospace, monospace; font-size: 0.95rem; }
  ul.commits { list-style: none; padding-left: 0; font-size: 0.9rem; }
  ul.commits li { padding: 0.15rem 0; border-bottom: 1px solid #eee; }
  ul.commits code { color: #a33; }
  .progress ul { padding-left: 1.25rem; }
  code { background: #f0f0f0; padding: 0.1em 0.35em; border-radius: 4px; font-size: 0.9em; }
  footer { color: #888; font-size: 0.8rem; margin-top: 2rem; }
  @media (prefers-color-scheme: dark) {
    body { color: #e8e8e8; background: #17181a; }
    .card { background: #1f2023; border-color: #333; }
    .subtitle, footer { color: #999; }
    ul.commits li { border-color: #2c2c2e; }
    ul.commits code { color: #e08080; }
    code { background: #2c2c2e; }
  }
"""


def render(junit_xml_path: Path, output_dir: Path) -> None:
    progress_html = _markdown_to_html_lite(_read_progress())
    test_summary = html.escape(_parse_junit_summary(junit_xml_path))
    commits = _recent_commits()
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    commit_items = (
        "\n".join(f"      <li><code>{html.escape(c)}</code></li>" for c in commits)
        or "      <li>no commits found</li>"
    )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>nyc-apt-radar — progress</title>
<style>
{_CSS}
</style>
</head>
<body>
  <header>
    <h1>nyc-apt-radar</h1>
    <p class="subtitle">Build progress, generated {generated_at}</p>
  </header>
  <main>
    <section class="card">
      <h2>Latest test run</h2>
      <p class="test-summary">{test_summary}</p>
    </section>
    <section class="card">
      <h2>Recent commits</h2>
      <ul class="commits">
{commit_items}
      </ul>
    </section>
    <section class="card progress">
{progress_html}
    </section>
  </main>
  <footer>
    <p>Rendered by scripts/render_status_page.py, deployed via .github/workflows/pages.yml</p>
  </footer>
</body>
</html>
"""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(page, encoding="utf-8")


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: render_status_page.py <junit-xml-path> <output-dir>", file=sys.stderr)
        raise SystemExit(2)
    render(Path(sys.argv[1]), Path(sys.argv[2]))


if __name__ == "__main__":
    main()
