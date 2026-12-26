"""
AutoTraffic - utils.py
Description : Shared validators, file loaders, credential masking, and formatters.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

import ipaddress
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

from config import (
    DEFAULT_METHOD,
    DEFAULT_REFERER,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    MAX_RECOMMENDED_THREADS,
    MAX_RETRIES,
    SUPPORTED_FORMATS,
    SUPPORTED_METHODS,
)
from models import RunConfig

_LABEL_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_HOST_PORT_PREFIX_RE = re.compile(r"^[a-zA-Z0-9.\-]+:\d+(?:[/?#]|$)")
_IPV6_PREFIX_RE = re.compile(r"^\[[0-9a-fA-F:]+\](?::\d+)?(?:[/?#]|$)")


def _is_valid_hostname(host: str, *, allow_single_label_with_port: bool = False) -> bool:
    if not host or len(host) > 253:
        return False
    lower = host.lower()
    if lower == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    # Strip optional trailing DNS root dot
    stripped = host[:-1] if host.endswith(".") else host
    labels = stripped.split(".")
    if any(not _LABEL_RE.match(label) for label in labels):
        return False
    if len(labels) == 1:
        return allow_single_label_with_port
    # Reject purely numeric TLDs (e.g. malformed IPv4 like 1.2.3)
    return not labels[-1].isdigit()


def _has_control_or_whitespace(value: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_url(raw: str, *, allow_implicit_scheme: bool = False) -> tuple[str, bool]:
    """Validate an HTTP(S) URL and optionally prepend https:// when omitted."""
    candidate = raw.strip()
    if not candidate:
        raise ValueError("URL cannot be empty.")
    if _has_control_or_whitespace(candidate):
        raise ValueError("URL cannot contain spaces or control characters.")

    scheme_added = False
    if "://" not in candidate:
        if not allow_implicit_scheme:
            raise ValueError("URL must start with http:// or https://.")
        parsed_probe = urlsplit(candidate)
        if parsed_probe.scheme and not (
            _HOST_PORT_PREFIX_RE.match(candidate) or _IPV6_PREFIX_RE.match(candidate)
        ):
            raise ValueError(
                f"Unsupported scheme '{parsed_probe.scheme}:'. Only http:// and https:// are allowed."
            )
        candidate = f"https://{candidate}"
        scheme_added = True

    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(
            f"Unsupported URL scheme '{parsed.scheme}://'. Only http:// and https:// are allowed."
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL contains an invalid port number.") from exc

    if not _is_valid_hostname(parsed.hostname or "", allow_single_label_with_port=port is not None):
        raise ValueError(f"URL contains an invalid hostname: '{parsed.hostname or ''}'.")

    return candidate, scheme_added


def validate_requests_count(value: int) -> int:
    """Validate total request count (>= 1)."""
    if value < 1:
        raise ValueError("Total requests must be an integer >= 1.")
    return value


def validate_threads_count(threads: int, total_requests: int) -> tuple[int, list[str]]:
    """Validate and safely clamp thread count against safety limit and total requests."""
    if threads < 1:
        raise ValueError("Concurrent threads must be an integer >= 1.")
    warnings: list[str] = []
    effective = threads
    if effective > MAX_RECOMMENDED_THREADS:
        warnings.append(
            f"Threads ({threads}) exceeds recommended limit of {MAX_RECOMMENDED_THREADS}; clamping to {MAX_RECOMMENDED_THREADS}."
        )
        effective = MAX_RECOMMENDED_THREADS
    if effective > total_requests:
        warnings.append(
            f"Threads ({effective}) exceeds total requests ({total_requests}); clamping to {total_requests}."
        )
        effective = total_requests
    return effective, warnings


def parse_delay(raw: str) -> tuple[float, float, str]:
    """Parse fixed delay ('1.5') or range ('0.5-2.5') in seconds."""
    text = raw.strip()
    if not text:
        raise ValueError("Delay cannot be empty. Use a number (e.g., 0.5) or range (e.g., 1-3).")

    if "-" in text:
        parts = text.split("-")
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise ValueError(
                f"Invalid delay '{raw}'. Use a non-negative number or min-max range (e.g., 1-3)."
            )
        low_s, high_s = parts[0].strip(), parts[1].strip()
        try:
            low, high = float(low_s), float(high_s)
        except ValueError as exc:
            raise ValueError(f"Invalid delay '{raw}'. Values must be numbers.") from exc
        normalized = f"{low_s}-{high_s}"
    else:
        try:
            low = float(text)
            high = low
        except ValueError as exc:
            raise ValueError(f"Invalid delay '{raw}'. Value must be a number.") from exc
        normalized = text

    if not (math.isfinite(low) and math.isfinite(high)):
        raise ValueError("Delay values must be finite numbers.")
    if low < 0 or high < 0:
        raise ValueError("Delay values cannot be negative.")
    if high < low:
        raise ValueError(f"Delay maximum ({high}) must be >= minimum ({low}).")
    return low, high, normalized


def validate_method(raw: str) -> str:
    """Validate HTTP method against supported choices."""
    method = raw.strip().upper()
    if method not in SUPPORTED_METHODS:
        raise ValueError(f"Unsupported method '{raw}'. Choose from: {', '.join(SUPPORTED_METHODS)}.")
    return method


def validate_timeout(timeout: float) -> float:
    """Validate request timeout (> 0 and finite)."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be a finite number greater than 0.")
    return timeout


def validate_retries(retries: int) -> int:
    """Validate retry count within [0, MAX_RETRIES]."""
    if retries < 0 or retries > MAX_RETRIES:
        raise ValueError(f"Retries must be an integer between 0 and {MAX_RETRIES}.")
    return retries


def validate_user_agent(raw: str) -> str:
    """Validate 'random' keyword or explicit User-Agent header value."""
    value = raw.strip()
    if not value:
        raise ValueError("User-Agent cannot be empty (use 'random' for rotation).")
    if "\r" in value or "\n" in value:
        raise ValueError("User-Agent cannot contain newline characters.")
    if value.lower() == "random":
        return "random"
    return value


def validate_referer(raw: str) -> str:
    """Validate 'random', 'none', or an explicit HTTP(S) Referer URL."""
    value = raw.strip()
    if not value:
        raise ValueError("Referer cannot be empty (use 'random', 'none', or a URL).")
    if value.lower() in ("random", "none"):
        return value.lower()
    url, _ = validate_url(value, allow_implicit_scheme=False)
    return url


def parse_headers(raw_headers: list[str] | None) -> dict[str, str]:
    """Parse repeatable 'Key: Value' CLI header arguments safely."""
    headers: dict[str, str] = {}
    if not raw_headers:
        return headers
    for entry in raw_headers:
        if ":" not in entry:
            raise ValueError(f"Malformed header '{entry}'. Expected format 'Key: Value'.")
        name, value = entry.split(":", 1)
        name = name.strip()
        value = value.strip()
        if not name or not _HEADER_NAME_RE.match(name):
            raise ValueError(f"Invalid header name '{name}' in '{entry}'.")
        if "\r" in value or "\n" in value:
            raise ValueError(f"Header value for '{name}' cannot contain newline characters.")
        headers[name] = value
    return headers


def _read_non_comment_lines(path: Path, label: str) -> list[tuple[int, str]]:
    if not path.exists():
        raise ValueError(f"{label} file not found: {path}")
    if not path.is_file():
        raise ValueError(f"{label} path is not a file: {path}")
    try:
        content = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"Unable to read {label.lower()} file '{path}': {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} file '{path}' must be UTF-8 encoded text.") from exc

    entries: list[tuple[int, str]] = []
    for line_no, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            entries.append((line_no, stripped))
    return entries


def load_targets_file(path: Path) -> list[str]:
    """Load and validate HTTP(S) target URLs from a .txt file."""
    entries = _read_non_comment_lines(path, "Targets")
    if not entries:
        raise ValueError(f"Targets file '{path}' contains no URLs.")
    targets: list[str] = []
    for line_no, entry in entries:
        try:
            url, _ = validate_url(entry, allow_implicit_scheme=False)
        except ValueError as exc:
            raise ValueError(f"Invalid URL in '{path}' line {line_no}: {exc}") from exc
        targets.append(url)
    return targets


def load_proxies_file(path: Path) -> list[str]:
    """Load and validate HTTP(S) proxy entries from a .txt file."""
    entries = _read_non_comment_lines(path, "Proxies")
    if not entries:
        raise ValueError(f"Proxies file '{path}' contains no valid proxy entries.")
    proxies: list[str] = []
    for line_no, entry in entries:
        if _has_control_or_whitespace(entry):
            raise ValueError(
                f"Invalid proxy in '{path}' line {line_no}: cannot contain whitespace."
            )
        parsed = urlsplit(entry)
        if parsed.scheme.lower() not in ("http", "https"):
            raise ValueError(
                f"Invalid proxy in '{path}' line {line_no}: use http:// or https:// scheme."
            )
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError(
                f"Invalid proxy in '{path}' line {line_no}: invalid port number."
            ) from exc
        if not _is_valid_hostname(parsed.hostname or "", allow_single_label_with_port=port is not None):
            raise ValueError(
                f"Invalid proxy in '{path}' line {line_no}: invalid hostname."
            )
        proxies.append(entry)
    return proxies


def mask_proxy(proxy_url: str | None) -> str:
    """Mask proxy credentials so secrets never appear in logs or reports."""
    if not proxy_url:
        return "direct"
    parsed = urlsplit(proxy_url)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        host_port = parsed.netloc.rsplit("@", 1)[-1]
        return f"{parsed.scheme}://***@{host_port}"
    return f"{parsed.scheme}://{parsed.netloc}"


def infer_output_format(output_path: Path, explicit_format: str | None) -> str:
    """Determine report format from explicit flag or file extension."""
    if explicit_format:
        fmt = explicit_format.strip().lower()
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(
                f"Unsupported format '{explicit_format}'. Choose from: {', '.join(SUPPORTED_FORMATS)}."
            )
        return fmt
    ext = output_path.suffix.lower()
    if ext == ".json":
        return "json"
    if ext == ".txt":
        return "txt"
    raise ValueError(
        f"Cannot infer report format from '{output_path.name}'. Use .json, .txt, or --format."
    )


def format_bytes(num_bytes: int) -> str:
    """Format byte counts into concise human-readable units."""
    value = float(max(0, num_bytes))
    if value < 1024:
        return f"{int(value)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}"
    return f"{value:.1f} TB"


def _quote_arg(value: str) -> str:
    if any(ch.isspace() or ch in "\"'&|;()" for ch in value):
        escaped = value.replace('"', '\\"')
        return f'"{escaped}"'
    return value


def format_cli_command(config: RunConfig) -> str:
    """Build an equivalent CLI command string without exposing proxy secrets."""
    parts = ["python main.py"]
    if config.targets_file:
        parts.extend(["-l", _quote_arg(str(config.targets_file))])
    elif config.targets:
        parts.extend(["-u", _quote_arg(config.targets[0])])

    parts.extend(["-n", str(config.total_requests)])
    parts.extend(["-t", str(config.threads)])
    parts.extend(["-d", _quote_arg(config.delay_raw)])

    if config.method != DEFAULT_METHOD:
        parts.extend(["-m", config.method])
    if config.timeout != DEFAULT_TIMEOUT:
        parts.extend(["--timeout", f"{config.timeout:g}"])
    if config.retries != DEFAULT_RETRIES:
        parts.extend(["--retries", str(config.retries)])
    if config.proxies_file:
        parts.extend(["-p", _quote_arg(str(config.proxies_file))])
    for key, val in config.headers.items():
        parts.extend(["-H", _quote_arg(f"{key}: {val}")])
    if config.user_agent != DEFAULT_USER_AGENT:
        parts.extend(["--user-agent", _quote_arg(config.user_agent)])
    if config.referer != DEFAULT_REFERER:
        parts.extend(["--referer", _quote_arg(config.referer)])
    if not config.allow_redirects:
        parts.append("--no-redirects")
    if not config.verify_tls:
        parts.append("--insecure")
    if config.output_path:
        parts.extend(["-o", _quote_arg(str(config.output_path))])
        if config.output_format:
            inferred = config.output_path.suffix.lower().lstrip(".")
            if config.output_format != inferred:
                parts.extend(["--format", config.output_format])
    if config.quiet:
        parts.append("-q")
    if config.no_color:
        parts.append("--no-color")

    return " ".join(parts)


def is_default_delay(raw: str) -> bool:
    """Return True when raw delay matches the default delay string."""
    return raw.strip() == DEFAULT_DELAY


def is_default_requests(count: int) -> bool:
    """Return True when count matches the default request count."""
    return count == DEFAULT_REQUESTS


def is_default_threads(count: int) -> bool:
    """Return True when count matches the default thread count."""
    return count == DEFAULT_THREADS
