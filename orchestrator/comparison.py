"""Render private Markdown and standalone HTML from validated campaign metrics."""

import html

from outcomes import (
    CHECK_NAMES,
    CHIP_CLASS,
    MEASUREMENT_NOTES,
    MODES,
    QUICK_CHECKS,
    SCOPE_TEXT,
    STATE_TEXT,
    collect,
    decision_lines,
    enrich,
    failure_lines,
    fixed,
    known,
    passed_count,
    run_facts,
    stability_lines,
    whole_text,
)


def md_cell(value: str) -> str:
    """Make one string safe for a Markdown table cell."""

    return value.replace("|", "\\|").replace("\n", " ")


def column_spec(mode: str) -> list[tuple[str, str | None, str]]:
    """Return (header, job key, kind) for each mode's result table."""

    if mode == "quick":
        return [
            ("Job", "name", "text"),
            ("Outcome", "text", "chip"),
            ("Tool check", "tool", "check"),
            ("Answer check", "answer", "check"),
            ("Elapsed (s)", "elapsed_s", "time"),
            ("Input (tokens)", "input", "count"),
        ]

    base = [
        ("Job", "name", "text"),
        ("Outcome", "text", "chip"),
    ]
    metrics = [
        ("Decode (tok/s)", "decode_tps", "rate"),
        ("First token (s)", "first_s", "time2"),
        ("Elapsed (s)", "elapsed_s", "time"),
        ("Input (tokens)", "input", "count"),
    ]
    middle = [
        ("Attempts", "attempts", "attempts"),
        ("Checks passed", None, "passed"),
    ]

    return (
        base
        + [
            ("Case", "case", "case"),
            ("KV cache", "kv", "str"),
            ("Drafter", "drafter", "str"),
        ]
        + middle
        + metrics
        + [
            ("Peak RAM (MiB)", "ram_mib", "count"),
            ("Peak VRAM (MiB)", "vram_mib", "count"),
        ]
    )


def markdown_cell(job: dict, key: str | None, kind: str, checks: tuple[str, ...]) -> str:
    """Render one table cell for Markdown from validated job data."""

    if kind == "text":
        return str(job[key])

    if kind == "chip":
        return job["text"]

    if kind == "check":
        return job["checks"][key].capitalize()

    if kind == "passed":
        return passed_count(job, checks)

    if kind == "attempts":
        return "unknown" if job["attempts"] is None else str(job["attempts"])

    if kind == "case":
        return "unknown" if job["case"] is None else str(job["case"])

    if kind == "str":
        return known(job[key])

    if kind == "rate" or kind == "time2":
        return fixed(job[key], 2)

    if kind == "time":
        return fixed(job[key], 1)

    return whole_text(job[key])


def summary_lines(jobs: list[dict], facts: dict, skipped: int) -> list[str]:
    """List outcome counts without rates."""

    lines = [
        f"Jobs reported: {len(jobs)}",
        f"Passed: {facts['passed']}",
        f"Failed: {facts['failed']}",
        f"Blocked: {facts['blocked']}",
        f"Out of memory: {facts['oom']}",
        f"Pending or running: {facts['waiting']}",
        f"Run complete: {'yes' if facts['complete'] else 'no'}",
    ]

    if skipped:
        lines.append(f"Skipped progress entries outside built-in labels: {skipped}")

    return lines


def markdown_report(mode: str, jobs: list[dict], facts: dict, skipped: int) -> str:
    """Render the full Markdown comparison report for one mode."""

    checks = QUICK_CHECKS if mode == "quick" else CHECK_NAMES
    spec = column_spec(mode)

    lines = [
        f"# Comparison report ({mode} mode)",
        "",
        "Private static report rendered from scheduler progress.",
        "",
        SCOPE_TEXT[mode],
        "",
        "## Summary",
        "",
    ]

    lines += [f"- {line}" for line in summary_lines(jobs, facts, skipped)]
    lines += ["", "## Results", ""]

    if jobs:
        headers = [md_cell(header) for header, _, _ in spec]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---"] * len(headers)) + "|")

        for job in jobs:
            cells = [md_cell(markdown_cell(job, key, kind, checks)) for _, key, kind in spec]
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append("No jobs reported.")

    if mode != "quick" and jobs:
        lines += ["", "## Check detail", ""]
        for job in jobs:
            detail = ", ".join(f"{name} {job['checks'][name]}" for name in checks)
            lines.append(f"- {job['name']}: {detail}")

    lines += ["", "## Failures and blockers", ""]
    lines += [f"- {line}" for line in failure_lines(jobs)]

    if mode != "quick":
        lines += ["", "## Stability", ""]
        lines += [f"- {line}" for line in stability_lines(jobs, checks)]

    lines += ["", "## Passing alternatives", ""]
    lines += [f"- {line}" for line in decision_lines(jobs, facts)]
    lines += ["", "## Measured values, estimates and unknowns", ""]
    lines += [f"- {note}" for note in MEASUREMENT_NOTES]

    return "\n".join(lines) + "\n"


# Inline stylesheet only: the report is private, static and offline.
CSS = """
:root { color-scheme: light dark; }
body { margin: 0; font-family: system-ui, sans-serif; background: #f6f7f9; color: #1a2233; }
main { max-width: 1100px; margin: 0 auto; padding: 24px 20px 48px; }
h1 { font-size: 1.5rem; margin: 0 0 4px; }
h2 {
  font-size: 1.15rem;
  margin: 32px 0 8px;
  border-bottom: 2px solid #d7dbe3;
  padding-bottom: 4px;
}
h3 { font-size: 1rem; margin: 20px 0 6px; }
p.meta, .muted { color: #5a6472; font-size: 0.9rem; }
.table-wrap { overflow-x: auto; }
table {
  border-collapse: collapse;
  width: 100%;
  font-size: 0.9rem;
  margin: 8px 0;
  background: #fff;
}
caption { text-align: left; font-weight: 600; padding: 4px 0; }
th, td { border: 1px solid #d7dbe3; padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #eceef2; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr:nth-child(even) { background: #f2f4f7; }
.chip, .badge {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 10px;
  font-size: 0.8rem;
  font-weight: 600;
}
.chip.pass, .badge.pass { background: #d9f2e3; color: #0b6b3a; }
.chip.fail, .badge.fail { background: #fbdcdc; color: #9c1c1c; }
.chip.warn { background: #fdeecb; color: #8a5a00; }
.chip.idle, .badge.unknown { background: #e3e6ea; color: #444c56; }
ul.chart { list-style: none; margin: 8px 0; padding: 0; }
ul.chart li {
  display: grid;
  grid-template-columns: 220px 1fr 130px;
  gap: 8px;
  align-items: center;
  padding: 3px 0;
}
.bar { background: #e3e6ea; border-radius: 4px; height: 14px; overflow: hidden; }
.bar > span { display: block; height: 100%; background: #3b6ea5; border-radius: 4px 0 0 4px; }
.bar-label { font-size: 0.85rem; overflow-wrap: anywhere; }
.bar-value { font-size: 0.85rem; font-variant-numeric: tabular-nums; text-align: right; }
@media (max-width: 640px) { ul.chart li { grid-template-columns: 1fr; } }
@media (prefers-color-scheme: dark) {
  body { background: #14171c; color: #e6e9ee; }
  h2 { border-color: #3a4150; }
  table { background: #1c2129; }
  th, td { border-color: #3a4150; }
  th { background: #232936; }
  tbody tr:nth-child(even) { background: #20252f; }
  .chip.idle, .badge.unknown { background: #333a46; color: #cdd3db; }
  .bar { background: #333a46; }
  .bar > span { background: #6fa3d8; }
  p.meta, .muted { color: #9aa3b0; }
}
"""

NUMERIC_KINDS = frozenset({"rate", "time", "time2", "count", "attempts"})


def escape(value: str) -> str:
    """Escape one string for HTML text content."""

    return html.escape(str(value), quote=True)


def chip(state: str) -> str:
    """Render the outcome chip with built-in wording and a fixed class."""

    text = STATE_TEXT.get(state, "unknown state")
    css = CHIP_CLASS.get(state, "idle")

    return f'<span class="chip {css}">{escape(text)}</span>'


def badge(outcome: str) -> str:
    """Render one check badge for pass, fail or unknown."""

    return f'<span class="badge {outcome}">{escape(outcome.capitalize())}</span>'


def html_cell(job: dict, key: str | None, kind: str, checks: tuple[str, ...]) -> str:
    """Render one table cell for HTML from validated job data."""

    if kind == "text":
        return escape(job[key])

    if kind == "chip":
        return chip(job["state"])

    if kind == "check":
        return badge(job["checks"][key])

    return escape(markdown_cell(job, key, kind, checks))


def html_table(
    caption: str,
    spec: list[tuple[str, str | None, str]],
    jobs: list[dict],
    checks: tuple[str, ...],
) -> str:
    """Render the results table with accessible headers and right-aligned numbers."""

    head = []

    for header, _, kind in spec:
        css = ' class="num"' if kind in NUMERIC_KINDS else ""
        head.append(f'<th scope="col"{css}>{escape(header)}</th>')

    body = []

    for job in jobs:
        cells = [f'<th scope="row">{escape(job["name"])}</th>']

        for _, key, kind in spec[1:]:
            css = ' class="num"' if kind in NUMERIC_KINDS else ""
            cells.append(f"<td{css}>{html_cell(job, key, kind, checks)}</td>")

        body.append("<tr>" + "".join(cells) + "</tr>")

    return (
        '<div class="table-wrap"><table>'
        f"<caption>{escape(caption)}</caption>"
        f"<thead><tr>{''.join(head)}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def bar_chart(title: str, entries: list[tuple[str, float]], unit: str, digits: int) -> str:
    """Render a horizontal CSS bar chart; the visible value carries the data."""

    if not entries:
        return f'<h3>{escape(title)}</h3><p class="muted">No measured values for this chart.</p>'

    peak = max(value for _, value in entries)
    items = []

    for label, value in entries:
        width = value / peak * 100 if peak > 0 else 0.0
        width = max(0.0, min(100.0, width))

        items.append(
            f'<li><span class="bar-label">{escape(label)}</span>'
            '<span class="bar" aria-hidden="true">'
            f'<span style="width:{width:.1f}%"></span></span>'
            f'<span class="bar-value">{value:.{digits}f} {escape(unit)}</span></li>'
        )

    return f'<h3>{escape(title)}</h3><ul class="chart">' + "".join(items) + "</ul>"


def chart_sections(mode: str, jobs: list[dict]) -> str:
    """Pick the horizontal charts that match the mode's measured metrics."""

    if mode == "quick":
        entries = [(job["name"], job["elapsed_s"]) for job in jobs if job["elapsed_s"] is not None]

        return (
            '<section aria-labelledby="charts"><h2 id="charts">Measured charts</h2>'
            + bar_chart("Elapsed time (seconds)", entries, "s", 1)
            + "</section>"
        )

    entries = [(job["name"], job["decode_tps"]) for job in jobs if job["decode_tps"] is not None]
    charts = bar_chart("Decode throughput (tokens per second)", entries, "tok/s", 2)

    for label, metric in [("RAM", "ram_mib"), ("GPU 0 VRAM", "vram_mib")]:
        memory = [(job["name"], job[metric]) for job in jobs if job[metric] is not None]
        charts += bar_chart(f"Sampled peak memory ({label}, system-wide)", memory, "MiB", 0)

    return (
        '<section aria-labelledby="charts"><h2 id="charts">Measured charts</h2>'
        + charts
        + "</section>"
    )


def check_table(jobs: list[dict]) -> str:
    """Render the per-check grid for comprehensive mode."""

    head = "".join(f'<th scope="col">{escape(name)}</th>' for name in CHECK_NAMES)
    body = []

    for job in jobs:
        cells = "".join(f"<td>{badge(job['checks'][name])}</td>" for name in CHECK_NAMES)
        body.append(f'<tr><th scope="row">{escape(job["name"])}</th>{cells}</tr>')

    return (
        '<div class="table-wrap"><table>'
        "<caption>Per-check results (built-in checks only)</caption>"
        f'<thead><tr><th scope="col">Job</th>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def html_report(mode: str, jobs: list[dict], facts: dict, skipped: int) -> str:
    """Render the full private static HTML page for one mode."""

    checks = QUICK_CHECKS if mode == "quick" else CHECK_NAMES
    spec = column_spec(mode)

    parts = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Comparison report ({escape(mode)} mode)</title>",
        f"<style>{CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f"<h1>Comparison report ({escape(mode)} mode)</h1>",
        '<p class="meta">Private static report from scheduler progress. '
        "No scripts, no remote resources.</p>",
        f'<p class="meta">{escape(SCOPE_TEXT[mode])}</p>',
        '<section aria-labelledby="summary"><h2 id="summary">Summary</h2><ul>',
        "".join(f"<li>{escape(line)}</li>" for line in summary_lines(jobs, facts, skipped)),
        "</ul></section>",
        '<section aria-labelledby="results"><h2 id="results">Results</h2>',
    ]

    if jobs:
        parts.append(html_table("Measured results", spec, jobs, checks))
    else:
        parts.append('<p class="muted">No jobs reported.</p>')

    parts.append("</section>")
    parts.append(
        '<section aria-labelledby="failures"><h2 id="failures">Failures and blockers</h2><ul>'
    )
    parts.append("".join(f"<li>{escape(line)}</li>" for line in failure_lines(jobs)))
    parts.append("</ul></section>")

    if mode != "quick":
        parts.append('<section aria-labelledby="stability"><h2 id="stability">Stability</h2><ul>')
        parts.append("".join(f"<li>{escape(line)}</li>" for line in stability_lines(jobs, checks)))
        parts.append("</ul></section>")

    parts.append(
        '<section aria-labelledby="decisions"><h2 id="decisions">Passing alternatives</h2><ul>'
    )
    parts.append("".join(f"<li>{escape(line)}</li>" for line in decision_lines(jobs, facts)))
    parts.append("</ul></section>")
    parts.append(chart_sections(mode, jobs))

    if mode != "quick" and jobs:
        parts.append('<section aria-labelledby="checks"><h2 id="checks">Check detail</h2>')
        parts.append(check_table(jobs))
        parts.append("</section>")

    parts.append(
        '<section aria-labelledby="measurement">'
        '<h2 id="measurement">Measured values, estimates and unknowns</h2><ul>'
    )
    parts.append("".join(f"<li>{escape(note)}</li>" for note in MEASUREMENT_NOTES))
    parts.append("</ul></section>")
    parts.extend(["</main>", "</body>", "</html>", ""])

    return "\n".join(parts) + "\n"


def render(mode: str, progress: dict, *, simulated: bool = False) -> tuple[str, str]:
    """Render one progress snapshot as (markdown, html) for a comparison mode."""

    if mode not in MODES:
        raise ValueError(f"unknown comparison mode: {mode!r}")

    jobs, skipped = collect(progress if isinstance(progress, dict) else {})

    for job in jobs:
        enrich(job)

    facts = run_facts(jobs)

    markdown = markdown_report(mode, jobs, facts, skipped)
    page = html_report(mode, jobs, facts, skipped)

    if simulated:
        markdown = markdown.replace("# Comparison report", "# SIMULATED comparison report", 1)
        page = page.replace("<h1>", "<h1>SIMULATED ", 1).replace("<title>", "<title>SIMULATED ", 1)

    return markdown, page
