"""
AutoTraffic - models.py
Description : Typed dataclasses for run configuration, request records, and summaries.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RunConfig:
    """Validated, immutable configuration for a single traffic session."""

    targets: tuple[str, ...]
    total_requests: int
    threads: int
    delay_min: float
    delay_max: float
    delay_raw: str
    method: str = "GET"
    timeout: float = 10.0
    retries: int = 0
    proxies: tuple[str, ...] = ()
    headers: dict[str, str] = field(default_factory=dict)
    user_agent: str = "random"
    referer: str = "random"
    allow_redirects: bool = True
    verify_tls: bool = True
    output_path: Path | None = None
    output_format: str | None = None
    quiet: bool = False
    no_color: bool = False
    targets_file: Path | None = None
    proxies_file: Path | None = None

    def to_sanitized_dict(self, mask_fn: Any) -> dict[str, Any]:
        """Serialize configuration safely without exposing proxy credentials."""
        return {
            "targets": list(self.targets),
            "targets_file": str(self.targets_file) if self.targets_file else None,
            "total_requests": self.total_requests,
            "threads": self.threads,
            "delay_seconds": self.delay_raw,
            "delay_min": self.delay_min,
            "delay_max": self.delay_max,
            "method": self.method,
            "timeout_seconds": self.timeout,
            "retries": self.retries,
            "proxy_count": len(self.proxies),
            "proxies": [mask_fn(p) for p in self.proxies],
            "proxies_file": str(self.proxies_file) if self.proxies_file else None,
            "custom_headers": dict(self.headers),
            "user_agent": self.user_agent,
            "referer": self.referer,
            "allow_redirects": self.allow_redirects,
            "verify_tls": self.verify_tls,
            "output_path": str(self.output_path) if self.output_path else None,
            "output_format": self.output_format,
            "quiet": self.quiet,
        }


@dataclass(frozen=True)
class RequestResult:
    """Telemetry record emitted for each completed or failed HTTP request."""

    index: int
    thread_name: str
    timestamp_iso: str
    target_url: str
    method: str
    status_code: int | None
    bytes_received: int
    latency_ms: float
    proxy_label: str
    retries_used: int
    error_type: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


@dataclass(frozen=True)
class SessionSummary:
    """Aggregated statistics computed after a session finishes or stops."""

    total_planned: int
    total_completed: int
    interrupted: bool
    status_2xx: int
    status_3xx: int
    status_4xx: int
    status_5xx: int
    network_errors: int
    success_rate_pct: float
    rps: float
    total_bytes: int
    elapsed_seconds: float
    min_latency_ms: float
    avg_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    max_latency_ms: float
    status_code_counts: dict[int, int]
    error_breakdown: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        data = asdict(self)
        data["status_code_counts"] = {
            str(code): count for code, count in sorted(self.status_code_counts.items())
        }
        return data
