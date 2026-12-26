"""
AutoTraffic - interactive.py
Description : Beginner-friendly interactive setup wizard using rich.prompt.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

import argparse
from pathlib import Path
from typing import Callable, TypeVar

from rich.console import Console
from rich.markup import escape
from rich.prompt import Confirm, Prompt

from config import MAX_RECOMMENDED_THREADS
from models import RunConfig
from ui import render_preflight
from utils import (
    format_cli_command,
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

T = TypeVar("T")


def _prompt_validated(
    console: Console,
    label: str,
    default: str,
    validator: Callable[[str], T],
) -> T:
    while True:
        raw = Prompt.ask(label, default=default, console=console)
        try:
            return validator(raw)
        except ValueError as exc:
            console.print(f"[red]Invalid input:[/red] {escape(str(exc))}")


def _parse_int(raw: str, label: str) -> int:
    text = raw.strip()
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError(f"{label} must be a whole number.") from exc


def _parse_float(raw: str, label: str) -> float:
    text = raw.strip()
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc


def _prompt_targets(console: Console) -> tuple[tuple[str, ...], Path | None]:
    mode = Prompt.ask(
        "Target Mode  [1] Single URL  [2] Target List File (.txt)",
        choices=["1", "2"],
        default="1",
        console=console,
    )
    if mode == "1":
        url, scheme_added = _prompt_validated(
            console,
            "Target URL",
            "https://example.com",
            lambda val: validate_url(val, allow_implicit_scheme=True),
        )
        if scheme_added:
            console.print(f"[dim]Normalized target URL to: {escape(url)}[/dim]")
        return (url,), None

    while True:
        raw_path = Prompt.ask("Path to targets .txt file", console=console).strip()
        path = Path(raw_path).expanduser()
        try:
            targets = load_targets_file(path)
            console.print(f"[dim]Loaded {len(targets)} valid target URL(s).[/dim]")
            return tuple(targets), path
        except ValueError as exc:
            console.print(f"[red]Invalid file:[/red] {escape(str(exc))}")


def _prompt_threads(console: Console, default_threads: int, total_requests: int) -> int:
    while True:
        raw = Prompt.ask("Concurrent Threads", default=str(default_threads), console=console)
        try:
            count = _parse_int(raw, "Concurrent threads")
            clamped, warnings = validate_threads_count(count, total_requests)
        except ValueError as exc:
            console.print(f"[red]Invalid input:[/red] {escape(str(exc))}")
            continue
        if count > MAX_RECOMMENDED_THREADS:
            console.print(
                f"[yellow]Warning:[/yellow] {count} threads exceeds the recommended limit of {MAX_RECOMMENDED_THREADS}."
            )
            if not Confirm.ask(
                f"Clamp threads to {clamped}?",
                default=True,
                console=console,
            ):
                continue
            return clamped
        for warning in warnings:
            console.print(f"[dim]Note: {escape(warning)}[/dim]")
        return clamped


def _prompt_optional_proxies(
    console: Console,
    existing_path: Path | None,
) -> tuple[tuple[str, ...], Path | None]:
    default_str = str(existing_path) if existing_path else ""
    while True:
        raw = Prompt.ask(
            "Proxy file path (.txt, Enter to skip)",
            default=default_str,
            show_default=bool(default_str),
            console=console,
        ).strip()
        if not raw:
            return (), None
        path = Path(raw).expanduser()
        try:
            proxies = load_proxies_file(path)
            console.print(f"[dim]Loaded {len(proxies)} proxy entry(ies).[/dim]")
            return tuple(proxies), path
        except ValueError as exc:
            console.print(f"[red]Invalid proxy file:[/red] {escape(str(exc))}")
            default_str = ""


def _prompt_optional_output(
    console: Console,
    existing_path: Path | None,
    explicit_format: str | None,
) -> tuple[Path | None, str | None]:
    default_str = str(existing_path) if existing_path else ""
    while True:
        raw = Prompt.ask(
            "Save report to file (e.g., report.json or result.txt, Enter to skip)",
            default=default_str,
            show_default=bool(default_str),
            console=console,
        ).strip()
        if not raw:
            return None, None
        path = Path(raw).expanduser()
        try:
            fmt = infer_output_format(path, explicit_format)
            return path, fmt
        except ValueError as exc:
            console.print(f"[red]Invalid output path:[/red] {escape(str(exc))}")
            default_str = ""


def run_wizard(console: Console, args: argparse.Namespace) -> RunConfig | None:
    """Guide the user through interactive configuration and confirm before starting."""
    console.print(
        "[dim]Interactive Setup - press Enter to accept default values, or Ctrl+C to exit.[/dim]\n"
    )

    # Pre-validate any flags already passed on the command line.
    headers = parse_headers(args.header)
    method = validate_method(args.method)
    timeout = validate_timeout(args.timeout)
    retries = validate_retries(args.retries)
    user_agent = validate_user_agent(args.user_agent)
    referer = validate_referer(args.referer)
    quiet = bool(args.quiet)

    proxies: tuple[str, ...] = ()
    proxies_file: Path | None = args.proxies
    if proxies_file is not None:
        proxies = tuple(load_proxies_file(proxies_file))

    output_path: Path | None = args.output
    output_format: str | None = (
        infer_output_format(output_path, args.format) if output_path is not None else None
    )

    # Validate seeded basic numeric/delay defaults before prompting.
    default_requests = validate_requests_count(args.requests)
    validate_threads_count(args.threads, max(args.threads, 1))
    default_threads = args.threads
    parse_delay(args.delay)

    # Step A - Basic Settings
    targets, targets_file = _prompt_targets(console)
    total_requests = _prompt_validated(
        console,
        "Total Requests",
        str(default_requests),
        lambda val: validate_requests_count(_parse_int(val, "Total requests")),
    )
    threads = _prompt_threads(console, default_threads, total_requests)
    delay_min, delay_max, delay_raw = _prompt_validated(
        console,
        "Delay Range (seconds, e.g., 0, 1.5, or 1-3)",
        args.delay,
        parse_delay,
    )

    # Step B - Advanced Settings (collapsed by default)
    console.print()
    if Confirm.ask(
        "Configure advanced settings (method, timeout, retries, proxy, export)?",
        default=False,
        console=console,
    ):
        method = _prompt_validated(
            console,
            "HTTP Method (GET or HEAD)",
            method,
            validate_method,
        )
        timeout = _prompt_validated(
            console,
            "Timeout (seconds)",
            f"{timeout:g}",
            lambda val: validate_timeout(_parse_float(val, "Timeout")),
        )
        retries = _prompt_validated(
            console,
            "Retries on transient errors / 502-504 (0-5)",
            str(retries),
            lambda val: validate_retries(_parse_int(val, "Retries")),
        )
        proxies, proxies_file = _prompt_optional_proxies(console, proxies_file)
        user_agent = _prompt_validated(
            console,
            "User-Agent ('random' or custom string)",
            user_agent,
            validate_user_agent,
        )
        referer = _prompt_validated(
            console,
            "Referer ('random', 'none', or URL)",
            referer,
            validate_referer,
        )
        output_path, output_format = _prompt_optional_output(
            console, output_path, args.format
        )
        quiet = Confirm.ask(
            "Quiet mode (hide per-request logs, show progress & summary only)?",
            default=quiet,
            console=console,
        )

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
        quiet=quiet,
        no_color=bool(args.no_color),
        targets_file=targets_file,
        proxies_file=proxies_file,
    )

    # Step C - Pre-Flight Preview, Equivalent CLI Command & Confirmation
    console.print()
    render_preflight(console, config)
    console.print(f"[dim]Tip: Run directly next time with: {escape(format_cli_command(config))}[/dim]\n")
    if not Confirm.ask("Start traffic simulation?", default=True, console=console):
        console.print("[dim]Simulation cancelled.[/dim]")
        return None
    console.print()
    return config
