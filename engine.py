"""
AutoTraffic - engine.py
Description : Multi-threaded HTTP worker pool, retry handling, streaming I/O, and metrics.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import random
import statistics
import threading
import time
from typing import Callable
import warnings

import requests
from urllib3.exceptions import InsecureRequestWarning

from config import (
    REFERERS,
    RETRYABLE_STATUS_CODES,
    RETRY_BACKOFF_BASE_SECONDS,
    RETRY_BACKOFF_MAX_SECONDS,
    STREAM_CHUNK_SIZE,
    USER_AGENTS,
)
from models import RequestResult, RunConfig, SessionSummary
from utils import mask_proxy

ResultCallback = Callable[[RequestResult, int, int], None]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _clean_error_message(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    if len(text) > 200:
        return f"{text[:197]}..."
    return text or type(exc).__name__


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_values) - 1)
    weight = rank - low
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * weight


def _build_headers(config: RunConfig) -> dict[str, str]:
    headers: dict[str, str] = {}
    ua = random.choice(USER_AGENTS) if config.user_agent == "random" else config.user_agent
    headers["User-Agent"] = ua

    if config.referer == "random":
        headers["Referer"] = random.choice(REFERERS)
    elif config.referer != "none":
        headers["Referer"] = config.referer

    # Apply explicit user headers last, overriding defaults case-insensitively.
    for key, value in config.headers.items():
        lower_key = key.lower()
        for existing in list(headers):
            if existing.lower() == lower_key:
                del headers[existing]
        headers[key] = value
    return headers


def _execute_single_request(
    session: requests.Session,
    config: RunConfig,
    index: int,
    thread_name: str,
    target_url: str,
    proxy_url: str | None,
    stop_event: threading.Event,
) -> RequestResult:
    proxy_label = mask_proxy(proxy_url)
    proxies_arg = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    headers = _build_headers(config)

    status_code: int | None = None
    bytes_received = 0
    latency_ms = 0.0
    error_type: str | None = None
    error_message: str | None = None
    retries_used = 0
    timestamp_iso = _utc_now_iso()

    for attempt in range(config.retries + 1):
        retries_used = attempt
        status_code = None
        bytes_received = 0
        error_type = None
        error_message = None
        should_retry = False

        t0 = time.perf_counter()
        try:
            with session.request(
                method=config.method,
                url=target_url,
                headers=headers,
                proxies=proxies_arg,
                timeout=config.timeout,
                allow_redirects=config.allow_redirects,
                verify=config.verify_tls,
                stream=True,
            ) as resp:
                status_code = resp.status_code
                if config.method != "HEAD":
                    for chunk in resp.iter_content(chunk_size=STREAM_CHUNK_SIZE):
                        if chunk:
                            bytes_received += len(chunk)
                        if stop_event.is_set():
                            break
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if status_code in RETRYABLE_STATUS_CODES and attempt < config.retries:
                    should_retry = True
        except requests.exceptions.SSLError as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = "SSLError"
            error_message = _clean_error_message(exc)
        except requests.exceptions.ProxyError as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = "ProxyError"
            error_message = _clean_error_message(exc)
            should_retry = attempt < config.retries
        except requests.exceptions.TooManyRedirects as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = "TooManyRedirects"
            error_message = _clean_error_message(exc)
        except requests.exceptions.Timeout as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = "Timeout"
            error_message = _clean_error_message(exc)
            should_retry = attempt < config.retries
        except requests.exceptions.ConnectionError as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = "ConnectionError"
            error_message = _clean_error_message(exc)
            should_retry = attempt < config.retries
        except requests.exceptions.RequestException as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            error_type = type(exc).__name__
            error_message = _clean_error_message(exc)

        if not should_retry or stop_event.is_set():
            break

        backoff = min(RETRY_BACKOFF_BASE_SECONDS * (2**attempt), RETRY_BACKOFF_MAX_SECONDS)
        if stop_event.wait(backoff):
            break

    return RequestResult(
        index=index,
        thread_name=thread_name,
        timestamp_iso=timestamp_iso,
        target_url=target_url,
        method=config.method,
        status_code=status_code,
        bytes_received=bytes_received,
        latency_ms=round(latency_ms, 2),
        proxy_label=proxy_label,
        retries_used=retries_used,
        error_type=error_type,
        error_message=error_message,
    )


def build_summary(
    config: RunConfig,
    results: list[RequestResult],
    elapsed_seconds: float,
    interrupted: bool,
) -> SessionSummary:
    """Aggregate per-request records into a SessionSummary."""
    total_completed = len(results)
    status_2xx = 0
    status_3xx = 0
    status_4xx = 0
    status_5xx = 0
    network_errors = 0
    total_bytes = 0
    status_counts: Counter[int] = Counter()
    error_counts: Counter[str] = Counter()
    latency_samples: list[float] = []

    for res in results:
        total_bytes += res.bytes_received
        if res.status_code is not None:
            status_counts[res.status_code] += 1
            latency_samples.append(res.latency_ms)
            if 200 <= res.status_code < 300:
                status_2xx += 1
            elif 300 <= res.status_code < 400:
                status_3xx += 1
            elif 400 <= res.status_code < 500:
                status_4xx += 1
            elif 500 <= res.status_code < 600:
                status_5xx += 1
        else:
            network_errors += 1
            error_counts[res.error_type or "RequestException"] += 1

    latency_samples.sort()
    min_lat = latency_samples[0] if latency_samples else 0.0
    max_lat = latency_samples[-1] if latency_samples else 0.0
    avg_lat = statistics.fmean(latency_samples) if latency_samples else 0.0
    p50_lat = _percentile(latency_samples, 50.0)
    p95_lat = _percentile(latency_samples, 95.0)

    successful = status_2xx + status_3xx
    success_rate = (successful / total_completed * 100.0) if total_completed else 0.0
    rps = (total_completed / elapsed_seconds) if elapsed_seconds > 0 else 0.0

    return SessionSummary(
        total_planned=config.total_requests,
        total_completed=total_completed,
        interrupted=interrupted,
        status_2xx=status_2xx,
        status_3xx=status_3xx,
        status_4xx=status_4xx,
        status_5xx=status_5xx,
        network_errors=network_errors,
        success_rate_pct=round(success_rate, 2),
        rps=round(rps, 2),
        total_bytes=total_bytes,
        elapsed_seconds=round(elapsed_seconds, 3),
        min_latency_ms=round(min_lat, 2),
        avg_latency_ms=round(avg_lat, 2),
        p50_latency_ms=round(p50_lat, 2),
        p95_latency_ms=round(p95_lat, 2),
        max_latency_ms=round(max_lat, 2),
        status_code_counts=dict(sorted(status_counts.items())),
        error_breakdown=dict(error_counts.most_common()),
    )


def run_session(
    config: RunConfig,
    stop_event: threading.Event,
    on_result: ResultCallback | None = None,
) -> tuple[SessionSummary, list[RequestResult]]:
    """Execute the configured load-test session with pooled thread-local sessions."""
    effective_threads = min(config.threads, config.total_requests)
    worker_pad = max(2, len(str(effective_threads)))

    lock = threading.Lock()
    sessions_lock = threading.Lock()
    thread_local = threading.local()
    active_sessions: list[requests.Session] = []

    next_index = 0
    completed_count = 0
    results: list[RequestResult] = []
    num_targets = len(config.targets)
    num_proxies = len(config.proxies)

    def get_session() -> requests.Session:
        session: requests.Session | None = getattr(thread_local, "session", None)
        if session is None:
            session = requests.Session()
            thread_local.session = session
            with sessions_lock:
                active_sessions.append(session)
        return session

    def worker(worker_id: int) -> None:
        nonlocal next_index, completed_count
        thread_name = f"T-{worker_id:0{worker_pad}d}"
        session = get_session()
        worker_done = 0

        while not stop_event.is_set():
            if worker_done > 0 and config.delay_max > 0:
                delay = (
                    config.delay_min
                    if config.delay_min == config.delay_max
                    else random.uniform(config.delay_min, config.delay_max)
                )
                if stop_event.wait(delay):
                    break

            with lock:
                if stop_event.is_set() or next_index >= config.total_requests:
                    break
                next_index += 1
                req_index = next_index

            target_url = config.targets[(req_index - 1) % num_targets]
            proxy_url = config.proxies[(req_index - 1) % num_proxies] if num_proxies else None
            result = _execute_single_request(
                session=session,
                config=config,
                index=req_index,
                thread_name=thread_name,
                target_url=target_url,
                proxy_url=proxy_url,
                stop_event=stop_event,
            )
            worker_done += 1

            with lock:
                results.append(result)
                completed_count += 1
                if on_result is not None:
                    on_result(result, completed_count, config.total_requests)

    start_wall = time.perf_counter()
    try:
        with warnings.catch_warnings():
            if not config.verify_tls:
                warnings.simplefilter("ignore", InsecureRequestWarning)
            with ThreadPoolExecutor(
                max_workers=effective_threads,
                thread_name_prefix="AutoTraffic",
            ) as executor:
                futures = [executor.submit(worker, i) for i in range(1, effective_threads + 1)]
                for future in futures:
                    future.result()
    finally:
        with sessions_lock:
            for session in active_sessions:
                session.close()
            active_sessions.clear()

    elapsed_seconds = time.perf_counter() - start_wall
    results.sort(key=lambda item: item.index)
    summary = build_summary(
        config=config,
        results=results,
        elapsed_seconds=elapsed_seconds,
        interrupted=stop_event.is_set(),
    )
    return summary, results
