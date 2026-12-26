"""
AutoTraffic - reporter.py
Description : Export sanitized execution reports in plain-text (.txt) and JSON (.json).
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

import json
from pathlib import Path
from typing import Any

from config import APP_AUTHOR, APP_GITHUB, APP_NAME, APP_PORTFOLIO, APP_VERSION
from models import RequestResult, RunConfig, SessionSummary
from utils import format_bytes, mask_proxy


def _tool_metadata() -> dict[str, str]:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "author": APP_AUTHOR,
        "github": APP_GITHUB,
        "portfolio": APP_PORTFOLIO,
    }


def _format_json_report(
    config: RunConfig,
    summary: SessionSummary,
    results: list[RequestResult],
    started_at_iso: str,
    finished_at_iso: str,
) -> str:
    payload: dict[str, Any] = {
        "tool": _tool_metadata(),
        "run_metadata": {
            "started_at": started_at_iso,
            "finished_at": finished_at_iso,
            "interrupted": summary.interrupted,
        },
        "config": config.to_sanitized_dict(mask_proxy),
        "summary": summary.to_dict(),
        "results": [item.to_dict() for item in results],
    }
    return json.dumps(payload, indent=2) + "\n"


def _format_text_report(
    config: RunConfig,
    summary: SessionSummary,
    results: list[RequestResult],
    started_at_iso: str,
    finished_at_iso: str,
) -> str:
    status_label = "Interrupted" if summary.interrupted else "Completed"
    sanitized = config.to_sanitized_dict(mask_proxy)
    lines: list[str] = [
        "=" * 72,
        f"{APP_NAME} v{APP_VERSION} - Execution Report",
        f"Author    : {APP_AUTHOR}",
        f"GitHub    : {APP_GITHUB}",
        f"Portfolio : {APP_PORTFOLIO}",
        "=" * 72,
        "",
        "Run Metadata",
        "-" * 72,
        f"Started   : {started_at_iso}",
        f"Finished  : {finished_at_iso}",
        f"Status    : {status_label}",
        "",
        "Configuration (Sanitized)",
        "-" * 72,
        f"Targets   : {len(config.targets)} ({', '.join(config.targets[:5])}{' ...' if len(config.targets) > 5 else ''})",
        f"Method    : {config.method}",
        f"Requests  : {config.total_requests}",
        f"Threads   : {config.threads}",
        f"Delay     : {config.delay_raw} s",
        f"Timeout   : {config.timeout:g} s",
        f"Retries   : {config.retries}",
        f"Proxies   : {sanitized['proxy_count']} ({', '.join(sanitized['proxies'][:3]) if sanitized['proxies'] else 'direct'})",
        f"Redirects : {'follow' if config.allow_redirects else 'disabled'}",
        f"TLS Check : {'enabled' if config.verify_tls else 'disabled (--insecure)'}",
        f"UA Mode   : {config.user_agent}",
        f"Referer   : {config.referer}",
    ]
    if config.headers:
        header_summary = ", ".join(f"{k}: {v}" for k, v in config.headers.items())
        lines.append(f"Headers   : {header_summary}")

    lines.extend(
        [
            "",
            "Execution Summary",
            "-" * 72,
            f"Completed    : {summary.total_completed}/{summary.total_planned}",
            f"Status       : {status_label}",
            f"Success Rate : {summary.success_rate_pct:.2f}% (2xx/3xx)",
            f"Throughput   : {summary.rps:.2f} req/s",
            f"Transferred  : {format_bytes(summary.total_bytes)}",
            f"Elapsed Time : {summary.elapsed_seconds:.3f} s",
            "",
            "Latency Metrics (HTTP Responses, ms)",
            "-" * 72,
            f"Min          : {summary.min_latency_ms:.2f} ms",
            f"Avg          : {summary.avg_latency_ms:.2f} ms",
            f"P50 (Median) : {summary.p50_latency_ms:.2f} ms",
            f"P95          : {summary.p95_latency_ms:.2f} ms",
            f"Max          : {summary.max_latency_ms:.2f} ms",
            "",
            "Status Code & Error Breakdown",
            "-" * 72,
        ]
    )

    has_breakdown = False
    for code, count in sorted(summary.status_code_counts.items()):
        lines.append(f"HTTP {code:<3}     : {count}")
        has_breakdown = True
    for err_name, count in summary.error_breakdown.items():
        lines.append(f"{err_name:<12} : {count}")
        has_breakdown = True
    if not has_breakdown:
        lines.append("No completed requests recorded.")

    lines.extend(["", "Request Log", "-" * 72])
    idx_width = max(3, len(str(config.total_requests)))
    for res in results:
        code_text = str(res.status_code) if res.status_code is not None else "ERR"
        size_text = format_bytes(res.bytes_received)
        lat_text = f"{res.latency_ms:.1f} ms"
        extra_parts: list[str] = []
        if res.retries_used:
            extra_parts.append(f"retries={res.retries_used}")
        if res.proxy_label != "direct":
            extra_parts.append(f"via={res.proxy_label}")
        if res.error_type:
            extra_parts.append(f"{res.error_type}: {res.error_message}")
        extra = f"  [{'; '.join(extra_parts)}]" if extra_parts else ""
        lines.append(
            f"{res.timestamp_iso}  [{res.thread_name}] #{res.index:0{idx_width}d}  "
            f"{code_text:<3}  {size_text:>8}  {lat_text:>10}  {res.method} {res.target_url}{extra}"
        )

    lines.append("")
    return "\n".join(lines)


def export_report(
    path: Path,
    fmt: str,
    config: RunConfig,
    summary: SessionSummary,
    results: list[RequestResult],
    started_at_iso: str,
    finished_at_iso: str,
) -> Path:
    """Write the execution report to disk using UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        content = _format_json_report(config, summary, results, started_at_iso, finished_at_iso)
    elif fmt == "txt":
        content = _format_text_report(config, summary, results, started_at_iso, finished_at_iso)
    else:
        raise ValueError(f"Unsupported report format: {fmt}")
    path.write_text(content, encoding="utf-8")
    return path.resolve()
