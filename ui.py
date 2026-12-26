"""
AutoTraffic - ui.py
Description : Minimalist rich terminal UI for banner, pre-flight, progress, and report.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

import os
from typing import Any

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from config import (
    APP_AUTHOR,
    APP_GITHUB,
    APP_NAME,
    APP_NOTICE,
    APP_PORTFOLIO,
    APP_TAGLINE,
    APP_VERSION,
)
from models import RequestResult, RunConfig, SessionSummary
from utils import format_bytes


def create_console(no_color: bool = False) -> Console:
    """Create a Console honoring --no-color and NO_COLOR environment variable."""
    disable_color = no_color or bool(os.environ.get("NO_COLOR"))
    return Console(no_color=disable_color, highlight=False)


def _status_style(status_code: int | None) -> str:
    if status_code is None:
        return "red"
    if 200 <= status_code < 300:
        return "green"
    if 300 <= status_code < 400:
        return "cyan"
    if 400 <= status_code < 500:
        return "yellow"
    return "red"


def render_banner(console: Console) -> None:
    """Render the minimalist startup banner when stdout is an interactive TTY."""
    if not console.is_terminal:
        return
    body = Text()
    body.append(APP_NAME, style="bold cyan")
    body.append(f" v{APP_VERSION}\n", style="bold white")
    body.append(f"{APP_TAGLINE}\n\n", style="white")
    body.append("Author: ", style="dim")
    body.append(APP_AUTHOR, style="white")
    body.append("  |  GitHub: ", style="dim")
    body.append(APP_GITHUB, style="cyan")
    body.append("  |  Portfolio: ", style="dim")
    body.append(APP_PORTFOLIO, style="cyan")
    body.append(f"\n{APP_NOTICE}", style="dim")

    panel = Panel(
        body,
        box=box.ROUNDED,
        border_style="cyan",
        padding=(1, 2),
        expand=False,
    )
    console.print(panel)
    console.print()


def render_preflight(console: Console, config: RunConfig) -> None:
    """Render the compact Pre-Flight Configuration Summary table."""
    table = Table(
        title="Pre-Flight Configuration",
        title_style="bold white",
        box=box.ROUNDED,
        border_style="dim",
        header_style="bold cyan",
        show_header=False,
        padding=(0, 1),
    )
    table.add_column("Setting", style="cyan", no_wrap=True)
    table.add_column("Value", style="white")

    if len(config.targets) == 1:
        target_display = escape(config.targets[0])
    else:
        source = f" ({config.targets_file})" if config.targets_file else ""
        preview = ", ".join(config.targets[:2])
        suffix = ", ..." if len(config.targets) > 2 else ""
        target_display = escape(f"{len(config.targets)} URLs{source}: {preview}{suffix}")

    proxy_display = (
        f"{len(config.proxies)} loaded (credentials masked)"
        if config.proxies
        else "Direct"
    )
    output_display = (
        f"{config.output_path} ({config.output_format})"
        if config.output_path
        else "None"
    )

    table.add_row("Target(s)", target_display)
    table.add_row("Method", config.method)
    table.add_row("Requests", str(config.total_requests))
    table.add_row("Threads", str(config.threads))
    table.add_row("Delay Range", f"{config.delay_raw} s")
    table.add_row("Timeout", f"{config.timeout:g} s")
    table.add_row("Retries", str(config.retries))
    table.add_row("Proxies", proxy_display)
    table.add_row("Output File", escape(output_display))
    if not config.allow_redirects:
        table.add_row("Redirects", "Disabled")
    if not config.verify_tls:
        table.add_row("TLS Verify", "[yellow]Disabled (--insecure)[/yellow]")
    if config.headers:
        table.add_row("Headers", escape(f"{len(config.headers)} custom header(s)"))

    console.print(table)
    console.print()


def _format_request_line(result: RequestResult, idx_width: int) -> Text:
    line = Text()
    code_text = str(result.status_code) if result.status_code is not None else "ERR"
    style = _status_style(result.status_code)

    line.append(f"[{result.thread_name}] ", style="dim")
    line.append(f"#{result.index:0{idx_width}d}  ", style="white")
    line.append(f"{code_text:<3}  ", style=f"bold {style}")
    line.append(f"{format_bytes(result.bytes_received):>8}  ", style="white")
    line.append(f"{result.latency_ms:>8.1f} ms  ", style="dim")
    line.append(f"{result.method} {result.target_url}", style="white")

    if result.retries_used > 0:
        line.append(f"  [retry {result.retries_used}]", style="yellow")
    if result.proxy_label != "direct":
        line.append(f"  via {result.proxy_label}", style="dim")
    if result.error_type:
        line.append(f"  ({result.error_type})", style="red")
    return line


class ExecutionDisplay:
    """Context manager pairing a live progress bar with clean per-request logs."""

    def __init__(self, console: Console, config: RunConfig) -> None:
        self._console = console
        self._quiet = config.quiet
        self._total = config.total_requests
        self._idx_width = max(3, len(str(config.total_requests)))
        self._progress: Progress | None = None
        self._task_id: Any = None

    def __enter__(self) -> "ExecutionDisplay":
        if self._console.is_terminal:
            self._progress = Progress(
                TextColumn("[cyan]Running[/cyan]"),
                BarColumn(bar_width=28, complete_style="cyan", finished_style="green"),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                TextColumn("[dim]ETA[/dim]"),
                TimeRemainingColumn(),
                console=self._console,
                transient=False,
            )
            self._progress.__enter__()
            self._task_id = self._progress.add_task("requests", total=self._total)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._progress is not None:
            self._progress.__exit__(exc_type, exc_val, exc_tb)
            self._progress = None
            self._console.print()

    def handle_result(self, result: RequestResult, completed: int, total: int) -> None:
        """Render a single request log line and advance the progress bar."""
        target_console = self._progress.console if self._progress is not None else self._console
        if not self._quiet:
            target_console.print(_format_request_line(result, self._idx_width))
        if self._progress is not None and self._task_id is not None:
            self._progress.update(self._task_id, completed=completed, total=total)


def render_report(console: Console, summary: SessionSummary) -> None:
    """Render final execution summary, latency percentiles, and status breakdown."""
    status_text = (
        "[yellow]Interrupted[/yellow]" if summary.interrupted else "[green]Completed[/green]"
    )

    summary_table = Table(
        title="Execution Summary",
        title_style="bold white",
        box=box.ROUNDED,
        border_style="dim",
        show_header=False,
        padding=(0, 1),
    )
    summary_table.add_column("Metric", style="cyan", no_wrap=True)
    summary_table.add_column("Value", style="white", justify="right")

    summary_table.add_row("Total Completed", f"{summary.total_completed} / {summary.total_planned}")
    summary_table.add_row("Status", status_text)
    rate_style = "green" if summary.success_rate_pct >= 95 else ("yellow" if summary.success_rate_pct >= 75 else "red")
    summary_table.add_row(
        "Success Rate (2xx/3xx)",
        f"[{rate_style}]{summary.success_rate_pct:.2f}%[/{rate_style}]",
    )
    summary_table.add_row("Throughput", f"{summary.rps:.2f} req/s")
    summary_table.add_row("Data Transferred", format_bytes(summary.total_bytes))
    summary_table.add_row("Total Elapsed Time", f"{summary.elapsed_seconds:.3f} s")

    latency_table = Table(
        title="Latency Metrics (ms)",
        title_style="bold white",
        box=box.ROUNDED,
        border_style="dim",
        show_header=False,
        padding=(0, 1),
    )
    latency_table.add_column("Percentile", style="cyan", no_wrap=True)
    latency_table.add_column("Latency", style="white", justify="right")

    latency_table.add_row("Min", f"{summary.min_latency_ms:.2f} ms")
    latency_table.add_row("Avg", f"{summary.avg_latency_ms:.2f} ms")
    latency_table.add_row("P50 (Median)", f"{summary.p50_latency_ms:.2f} ms")
    latency_table.add_row("P95", f"{summary.p95_latency_ms:.2f} ms")
    latency_table.add_row("Max", f"{summary.max_latency_ms:.2f} ms")

    console.print(summary_table)
    console.print(latency_table)
    if summary.total_completed > 0 and not summary.status_code_counts:
        console.print("[dim]Note: No HTTP responses received; latency metrics are 0.00 ms.[/dim]")

    if summary.status_code_counts or summary.error_breakdown:
        breakdown_table = Table(
            title="Status Code & Error Breakdown",
            title_style="bold white",
            box=box.ROUNDED,
            border_style="dim",
            padding=(0, 1),
        )
        breakdown_table.add_column("Category", style="white", no_wrap=True)
        breakdown_table.add_column("Count", style="white", justify="right")

        for code, count in sorted(summary.status_code_counts.items()):
            style = _status_style(code)
            breakdown_table.add_row(f"[{style}]HTTP {code}[/{style}]", str(count))
        for err_name, count in summary.error_breakdown.items():
            breakdown_table.add_row(f"[red]{escape(err_name)}[/red]", str(count))

        console.print(breakdown_table)

    console.print()
