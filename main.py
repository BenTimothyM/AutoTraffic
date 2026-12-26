"""
AutoTraffic - main.py
Description : CLI entry point, mode routing (Interactive vs Flag), and signal handling.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import signal
import sys
import threading

from rich.console import Console
from rich.markup import escape
from rich.prompt import Confirm

from config import (
    APP_AUTHOR,
    APP_GITHUB,
    APP_NAME,
    APP_VERSION,
    DEFAULT_DELAY,
    DEFAULT_METHOD,
    DEFAULT_REFERER,
    DEFAULT_REQUESTS,
    DEFAULT_RETRIES,
    DEFAULT_THREADS,
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    EXIT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_OK,
    SUPPORTED_FORMATS,
    SUPPORTED_METHODS,
)
from engine import run_session
from interactive import run_wizard
from models import RunConfig
from reporter import export_report
from ui import ExecutionDisplay, create_console, render_banner, render_preflight, render_report
from utils import (
    infer_output_format,
    load_proxies_file,
    load_targets_file,
    parse_delay,
    parse_headers,
    validate_method,
    validate_referer,
    validate_requests_count,
    validate_retries,
    validate_threads_count,
    validate_timeout,
    validate_url,
    validate_user_agent,
)


class _AutoTrafficParser(argparse.ArgumentParser):
    """ArgumentParser subclass returning exit code 1 on CLI parse errors."""

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise SystemExit(EXIT_ERROR)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _build_parser() -> argparse.ArgumentParser:
    epilog = (
        "Examples:\n"
        "  Interactive mode (guided setup):\n"
        "    python main.py\n\n"
        "  Basic CLI run:\n"
        "    python main.py -u https://example.com -n 30 -t 3\n\n"
        "  Custom delay, headers, and JSON export:\n"
        '    python main.py -u https://example.com -n 100 -t 5 -d 0.5-1.5 -H "Accept-Language: en-US" -o report.json\n\n'
        "  Batch target list with proxies and quiet output:\n"
        "    python main.py -l targets.txt -n 50 -t 4 -p proxies.txt -q -o summary.txt"
    )
    parser = _AutoTrafficParser(
        prog="main.py",
        description=f"{APP_NAME} v{APP_VERSION} - HTTP load-testing and synthetic traffic simulator.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    target_group = parser.add_argument_group("Target Options")
    target_mutex = target_group.add_mutually_exclusive_group()
    target_mutex.add_argument(
        "-u",
        "--url",
        type=str,
        default=None,
        help="Single target URL (http:// or https://). Launches interactive mode if omitted with -l.",
    )
    target_mutex.add_argument(
        "-l",
        "--list",
        type=Path,
        default=None,
        help="Path to .txt file with target URLs (one per line; supports # comments).",
    )

    load_group = parser.add_argument_group("Load & Timing Options")
    load_group.add_argument(
        "-n",
        "--requests",
        type=int,
        default=DEFAULT_REQUESTS,
        help=f"Total requests to execute (>= 1, default: {DEFAULT_REQUESTS}).",
    )
    load_group.add_argument(
        "-t",
        "--threads",
        type=int,
        default=DEFAULT_THREADS,
        help=f"Concurrent worker threads (>= 1, default: {DEFAULT_THREADS}).",
    )
    load_group.add_argument(
        "-d",
        "--delay",
        type=str,
        default=DEFAULT_DELAY,
        help=f"Delay per worker between requests in seconds: fixed or min-max (default: {DEFAULT_DELAY}).",
    )

    http_group = parser.add_argument_group("HTTP & Proxy Options")
    http_group.add_argument(
        "-m",
        "--method",
        type=str.upper,
        choices=SUPPORTED_METHODS,
        default=DEFAULT_METHOD,
        help=f"HTTP method (default: {DEFAULT_METHOD}).",
    )
    http_group.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Per-request timeout in seconds (> 0, default: {DEFAULT_TIMEOUT:g}).",
    )
    http_group.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"Retry attempts on transient errors or 502/503/504 (0-5, default: {DEFAULT_RETRIES}).",
    )
    http_group.add_argument(
        "-p",
        "--proxies",
        type=Path,
        default=None,
        help="Optional .txt file of HTTP(S) proxies (one per line).",
    )
    http_group.add_argument(
        "-H",
        "--header",
        action="append",
        default=None,
        help='Repeatable custom header formatted as "Key: Value".',
    )
    http_group.add_argument(
        "--user-agent",
        type=str,
        default=DEFAULT_USER_AGENT,
        help="'random' (rotate modern UAs) or explicit User-Agent string (default: random).",
    )
    http_group.add_argument(
        "--referer",
        type=str,
        default=DEFAULT_REFERER,
        help="'random', 'none', or explicit HTTP(S) Referer URL (default: random).",
    )
    http_group.add_argument(
        "--no-redirects",
        action="store_true",
        help="Disable following HTTP redirects.",
    )
    http_group.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification (emits a warning).",
    )

    output_group = parser.add_argument_group("Output & Display Options")
    output_group.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Export execution report to file (.json or .txt).",
    )
    output_group.add_argument(
        "--format",
        type=str.lower,
        choices=SUPPORTED_FORMATS,
        default=None,
        help="Force export format (txt or json), overriding file extension.",
    )
    output_group.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress per-request log lines; show banner (if TTY), progress, and summary.",
    )
    output_group.add_argument(
        "--no-color",
        action="store_true",
        help="Force plain monochrome output (also honors NO_COLOR and non-TTY stdout).",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} v{APP_VERSION} by {APP_AUTHOR} ({APP_GITHUB})",
    )
    return parser


def _build_config_from_args(args: argparse.Namespace) -> tuple[RunConfig, list[str]]:
    if args.list is not None:
        targets = tuple(load_targets_file(args.list.expanduser()))
        targets_file: Path | None = args.list.expanduser()
    else:
        url, _ = validate_url(args.url, allow_implicit_scheme=False)
        targets = (url,)
        targets_file = None

    total_requests = validate_requests_count(args.requests)
    threads, warnings = validate_threads_count(args.threads, total_requests)
    delay_min, delay_max, delay_raw = parse_delay(args.delay)
    method = validate_method(args.method)
    timeout = validate_timeout(args.timeout)
    retries = validate_retries(args.retries)
    headers = parse_headers(args.header)
    user_agent = validate_user_agent(args.user_agent)
    referer = validate_referer(args.referer)

    proxies: tuple[str, ...] = ()
    proxies_file: Path | None = None
    if args.proxies is not None:
        proxies_file = args.proxies.expanduser()
        proxies = tuple(load_proxies_file(proxies_file))

    output_path: Path | None = None
    output_format: str | None = None
    if args.output is not None:
        output_path = args.output.expanduser()
        output_format = infer_output_format(output_path, args.format)
    elif args.format is not None:
        warnings.append("--format was specified without -o/--output and will be ignored.")

    config = RunConfig(
        targets=targets,
        total_requests=total_requests,
        threads=threads,
        delay_min=delay_min,
        delay_max=delay_max,
        delay_raw=delay_raw,
        method=method,
        timeout=timeout,
        retries=retries,
        proxies=proxies,
        headers=headers,
        user_agent=user_agent,
        referer=referer,
        allow_redirects=not args.no_redirects,
        verify_tls=not args.insecure,
        output_path=output_path,
        output_format=output_format,
        quiet=bool(args.quiet),
        no_color=bool(args.no_color),
        targets_file=targets_file,
        proxies_file=proxies_file,
    )
    return config, warnings


def _execute_and_report(
    console: Console,
    err_console: Console,
    config: RunConfig,
) -> int:
    if not config.verify_tls:
        console.print(
            "[yellow]Warning:[/yellow] TLS certificate verification is disabled (--insecure).\n"
        )

    stop_event = threading.Event()
    previous_handler = signal.getsignal(signal.SIGINT)

    def _on_sigint(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _on_sigint)
    started_at_iso = _utc_now_iso()
    try:
        with ExecutionDisplay(console, config) as display:
            summary, results = run_session(
                config=config,
                stop_event=stop_event,
                on_result=display.handle_result,
            )
    finally:
        signal.signal(signal.SIGINT, previous_handler)
    finished_at_iso = _utc_now_iso()

    render_report(console, summary)

    if config.output_path is not None and config.output_format is not None:
        try:
            saved_path = export_report(
                path=config.output_path,
                fmt=config.output_format,
                config=config,
                summary=summary,
                results=results,
                started_at_iso=started_at_iso,
                finished_at_iso=finished_at_iso,
            )
            console.print(f"[green]Report saved:[/green] {escape(str(saved_path))}\n")
        except (OSError, ValueError) as exc:
            err_console.print(f"[red]Error saving report:[/red] {escape(str(exc))}")
            return EXIT_ERROR

    return EXIT_INTERRUPTED if summary.interrupted else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, route between Interactive and Flag modes, and execute."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    console = create_console(no_color=bool(args.no_color))
    err_console = Console(
        stderr=True,
        no_color=bool(args.no_color) or bool(os.environ.get("NO_COLOR")),
        highlight=False,
    )

    interactive_mode = args.url is None and args.list is None

    if interactive_mode:
        if not sys.stdin.isatty():
            err_console.print(
                "[red]Error:[/red] Target required (-u/--url or -l/--list) in non-interactive mode."
            )
            err_console.print("Usage: python main.py -u https://example.com -n 20 -t 3")
            return EXIT_ERROR

        render_banner(console)
        while True:
            try:
                config = run_wizard(console, args)
            except (KeyboardInterrupt, EOFError):
                console.print("\n[dim]Cancelled by user.[/dim]")
                return EXIT_INTERRUPTED
            except ValueError as exc:
                err_console.print(f"[red]Error:[/red] {escape(str(exc))}")
                return EXIT_ERROR

            if config is None:
                return EXIT_OK

            exit_code = _execute_and_report(console, err_console, config)
            if exit_code != EXIT_OK:
                return exit_code

            try:
                again = Confirm.ask("Run another session?", default=False, console=console)
            except (KeyboardInterrupt, EOFError):
                console.print("\n[dim]Cancelled by user.[/dim]")
                return EXIT_INTERRUPTED

            if not again:
                return EXIT_OK
            console.print()

    # CLI Flag Mode
    try:
        config, warnings = _build_config_from_args(args)
    except ValueError as exc:
        err_console.print(f"[red]Error:[/red] {escape(str(exc))}")
        return EXIT_ERROR

    render_banner(console)
    for warning in warnings:
        console.print(f"[yellow]Warning:[/yellow] {escape(warning)}")
    if warnings:
        console.print()

    if console.is_terminal and not config.quiet:
        render_preflight(console, config)

    return _execute_and_report(console, err_console, config)


if __name__ == "__main__":
    raise SystemExit(main())
