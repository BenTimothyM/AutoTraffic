![AutoTraffic banner](public/banner.svg)
<!--
  AutoTraffic
  Created by Ben Timothy
  GitHub: https://github.com/BenTimothyM
  Portfolio: http://nneb.is-a.dev/
-->
# AutoTraffic

> A lightweight, configurable HTTP load-testing and synthetic traffic simulation CLI for benchmarking authorized web endpoints, APIs, and server responsiveness.

Built by **[Ben Timothy](https://github.com/BenTimothyM)** · [GitHub](https://github.com/BenTimothyM) · [Portfolio](http://nneb.is-a.dev/)

**Stack:** Python 3.10+ · requests · rich · ThreadPoolExecutor · argparse

---

## What is this?

AutoTraffic sends controlled, multi-threaded HTTP `GET` or `HEAD` traffic against endpoints you are authorized to test, then reports throughput, transferred bytes, status breakdowns, error counts, and latency percentiles (`Min`, `Avg`, `P50`, `P95`, `Max`).

It works in two modes from the same entry point. Running `python main.py` with no target flags opens a guided interactive setup wizard built with `rich.prompt` so new users can configure a run step by step and see the equivalent CLI command before starting. Passing `-u` or `-l` skips prompts entirely and runs immediately for scripting and automation.

Under the hood, each worker thread reuses its own `requests.Session` for TCP keep-alive and streams response bodies in 16 KB chunks so memory stays flat even on large payloads. Proxy credentials are masked across logs, tips, and exported reports, and Ctrl+C stops dispatching immediately while still printing and saving the partial summary.

---

## Quickstart

```bash
git clone https://github.com/BenTimothyM/AutoTraffic.git
cd AutoTraffic

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

Then run interactively:

```bash
python main.py
```

Or run directly with flags:

```bash
python main.py -u https://example.com -n 30 -t 3
```

That's the whole setup. No API keys, no config file, no database.

To verify it works, point it at a local or authorized endpoint and confirm the session prints `[T-01] #001  200` lines followed by the Execution Summary and Latency Metrics tables.

---

## Usage

Interactive Mode (guided wizard, pre-seeded from any optional flags you pass):

```bash
python main.py
```

Single target:

```bash
python main.py -u https://example.com -n 30 -t 3
```

Custom delay range, header, and structured JSON report:

```bash
python main.py -u https://example.com -n 100 -t 5 -d 0.5-1.5 -H "Accept-Language: en-US" -o report.json
```

Batch target list with proxy rotation, quiet terminal output, and plain-text export:

```bash
python main.py -l targets.txt -n 50 -t 4 -p proxies.txt -q -o summary.txt
```

Example `targets.txt` and `proxies.txt` files ignore blank lines and lines starting with `#`, so you can keep notes inline:

```text
# targets.txt
https://example.com/
https://example.com/health
http://127.0.0.1:8000/api/status
```

```text
# proxies.txt (http:// and https:// only; credentials are masked everywhere)
http://127.0.0.1:8080
http://user:password@proxy.example.com:3128
```

| Flag | Long Flag | Meaning |
|---|---|---|
| `-u` | `--url` | single target URL (`http://` or `https://`); launches interactive mode if omitted with `-l` |
| `-l` | `--list` | read target URLs from a `.txt` file, cycled round-robin |
| `-n` | `--requests` | total requests to execute (`>= 1`, default `20`) |
| `-t` | `--threads` | concurrent worker threads (`>= 1`, default `3`; clamped at `50` and total requests) |
| `-d` | `--delay` | per-worker delay in seconds: fixed (`0`, `1.5`) or range (`0.5-2.5`, default `1-3`) |
| `-m` | `--method` | HTTP method: `GET` or `HEAD` (default `GET`) |
| | `--timeout` | per-request timeout in seconds (`> 0`, default `10`) |
| | `--retries` | retry attempts on transient errors or `502`/`503`/`504` (`0`-`5`, default `0`) |
| `-p` | `--proxies` | optional `.txt` file of `http://` or `https://` proxies |
| `-H` | `--header` | repeatable custom request header formatted as `"Key: Value"` |
| | `--user-agent` | `random` (rotates curated modern UAs) or explicit string (default `random`) |
| | `--referer` | `random`, `none`, or explicit HTTP(S) URL (default `random`) |
| | `--no-redirects` | disable following HTTP redirects |
| | `--insecure` | disable TLS certificate verification (prints a warning) |
| `-o` | `--output` | export report to a `.json` or `.txt` file |
| | `--format` | force export format (`txt` or `json`), overriding extension inference |
| `-q` | `--quiet` | hide per-request log lines; show banner (if TTY), progress, and summary |
| | `--no-color` | disable ANSI colors (also honors `NO_COLOR` and non-TTY stdout) |
| | `--version` | print version and author credits |

Exit codes: `0` completed normally (or cancelled at pre-flight confirmation), `1` validation/file/non-TTY/runtime error, `130` interrupted by user (`Ctrl+C` or `EOF`). On Ctrl+C the partial report is still saved if `-o` was provided and the summary still prints marked as `Interrupted`.

---

## How it works

1. **Route:** `main.py` checks whether `-u` or `-l` was supplied. Without either, it verifies `stdin` is a TTY and launches the interactive wizard in `interactive.py`; otherwise it parses flags directly.
2. **Validate:** both modes share the same validators in `utils.py` — strict scheme and hostname checks (`https://` auto-normalization is interactive-only), delay range parsing, CRLF-safe header validation, thread safety clamping, UTF-8 BOM-aware file loading, and proxy credential masking.
3. **Preview:** on TTY runs, `ui.py` prints a minimalist rounded banner and pre-flight configuration summary. Interactive mode also shows the equivalent CLI command so beginners can transition to flags naturally.
4. **Dispatch:** `engine.py` starts a `ThreadPoolExecutor` with thread-local `requests.Session` instances and assigns sequential request indices across workers. Target URLs and proxies rotate deterministically round-robin; workers pause between requests using `stop_event.wait(...)` so shutdown responds immediately.
5. **Execute & retry:** each request measures latency with `time.perf_counter()` and streams response bodies in 16 KB chunks to bound RAM usage. Transient network errors and `502`/`503`/`504` responses retry up to `--retries` times with short exponential backoff (`0.5s`, `1s`, `2s`, capped at `4s`).
6. **Stream:** structured `RequestResult` records flow out of `engine.py` via callback (never stdout) so `ui.py` renders synchronized progress and color-coded logs without flicker.
7. **Report:** after all worker sessions close cleanly, `ui.py` prints the execution summary, latency percentiles, and non-zero status/error breakdown. If `-o` is set, `reporter.py` writes the sanitized `.json` or `.txt` report, creating parent directories automatically.

---

## Status & error handling

| HTTP status | Color | Retryable | Meaning |
|---|---|---|---|
| `2xx` | Green | No | Success response; counted in success rate and latency metrics |
| `3xx` | Cyan | No | Redirect response (visible with `--no-redirects`); counted in success rate |
| `4xx` | Yellow | No | Client error (e.g., `401`, `403`, `404`, `429`) |
| `500`, `501`, other `5xx` | Red | No | Server error response |
| `502`, `503`, `504` | Red | Yes | Transient gateway/availability error; retried up to `--retries` |

Network failures are categorized separately so one failing request never terminates a worker thread:

| Error type | Retryable | Meaning |
|---|---|---|
| `Timeout` | Yes | Connect or read exceeded `--timeout` |
| `ConnectionError` | Yes | DNS failure, refused socket, or dropped connection |
| `ProxyError` | Yes | Configured proxy refused or failed the upstream connection |
| `SSLError` | No | TLS certificate or handshake failure |
| `TooManyRedirects` | No | Response exceeded redirect limit |
| `RequestException` | No | Other client/protocol error from `requests` |

---

## Output

During execution (unless `-q` is set), each request logs one aligned line above the live progress bar:

```text
[T-01] #001  200   14.2 KB   128.4 ms  GET https://example.com
[T-02] #002  200    8.6 KB    94.1 ms  GET https://example.com
[T-03] #003  302    0.4 KB    61.8 ms  GET https://example.com
[T-01] #004  503    1.1 KB   412.0 ms  GET https://example.com  [retry 1]
```

On completion (or interruption), AutoTraffic renders three compact tables: **Execution Summary** (`Total Completed`, `Status`, `Success Rate (2xx/3xx)`, `Throughput`, `Data Transferred`, `Total Elapsed Time`), **Latency Metrics (ms)** (`Min`, `Avg`, `P50 (Median)`, `P95`, `Max`), and **Status Code & Error Breakdown** (non-zero rows only).

With `-o report.json`, the exported file uses this top-level schema:

```json
{
  "tool": {
    "name": "AutoTraffic",
    "version": "1.0.0",
    "author": "Ben Timothy",
    "github": "https://github.com/BenTimothyM",
    "portfolio": "http://nneb.is-a.dev/"
  },
  "run_metadata": {
    "started_at": "2026-12-27T00:00:00.000+00:00",
    "finished_at": "2026-12-27T00:00:05.120+00:00",
    "interrupted": false
  },
  "config": {
    "targets": ["https://example.com"],
    "total_requests": 30,
    "threads": 3,
    "delay_seconds": "0.5-1.5",
    "method": "GET",
    "proxy_count": 0,
    "proxies": []
  },
  "summary": {
    "total_planned": 30,
    "total_completed": 30,
    "interrupted": false,
    "status_2xx": 30,
    "success_rate_pct": 100.0,
    "rps": 5.86,
    "total_bytes": 38400,
    "elapsed_seconds": 5.12,
    "min_latency_ms": 42.1,
    "avg_latency_ms": 88.4,
    "p50_latency_ms": 85.0,
    "p95_latency_ms": 145.3,
    "max_latency_ms": 172.8,
    "status_code_counts": { "200": 30 },
    "error_breakdown": {}
  },
  "results": [
    {
      "index": 1,
      "thread_name": "T-01",
      "timestamp_iso": "2026-12-27T00:00:00.010+00:00",
      "target_url": "https://example.com",
      "method": "GET",
      "status_code": 200,
      "bytes_received": 1280,
      "latency_ms": 84.2,
      "proxy_label": "direct",
      "retries_used": 0,
      "error_type": null,
      "error_message": null
    }
  ]
}
```

---

## Project structure

```text
AutoTraffic/
├── public/
│   └── banner.svg       # README header banner
├── main.py              # CLI entry point, mode routing, signal handling
├── config.py            # constants, defaults, User-Agent & Referer pools
├── models.py            # RunConfig, RequestResult, SessionSummary dataclasses
├── utils.py             # shared validators, loaders, masking, formatters
├── interactive.py       # guided setup wizard using rich.prompt
├── engine.py            # thread pool, session pooling, retries, metrics
├── ui.py                # minimalist rich banner, progress bar, report tables
├── reporter.py          # sanitized .txt and .json report exporter
├── requirements.txt     # external dependencies (requests, rich)
├── .gitignore           # cache, venv, logs, and output artifact ignores
└── README.md
```

---

## Ethics & safety

- **Authorized testing only.** Run AutoTraffic solely against systems you own or have explicit permission to benchmark.
- **Paced by default.** Defaults to `3` threads and a `1-3` second per-worker delay. Raise `-d` when targeting shared or rate-limited environments.
- **Bounded concurrency.** Worker threads are capped at `50` and never exceed total planned requests.
- **Read-only verbs.** Supports only `GET` and `HEAD`; it does not submit forms or send request payloads.
- **Credential hygiene.** Proxy usernames and passwords are masked (`http://***@host:port`) in console output, CLI tip strings, and exported reports. Custom headers reject CR/LF characters.

---

## Limitations

- Supports `GET` and `HEAD` over HTTP/1.1 (`requests`); no `POST` bodies, HTTP/2, or headless browser JavaScript execution.
- Proxy files support `http://` and `https://` schemes only (no SOCKS proxies without extra dependencies).
- `bytes_received` reflects decoded bytes yielded by `iter_content()`, so compressed (`gzip`/`br`) responses report decompressed size.
- Latency metrics aggregate completed HTTP responses only; if every request fails at the network layer, latency values report `0.00 ms`.
- Single-machine thread pool capped at `50` threads; not intended to replace distributed load generators.
- `--insecure` disables TLS verification globally for the duration of a session and prints a warning; use only for local or self-signed test targets.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| `Target required (-u/--url or -l/--list)` | `stdin` is not a TTY (e.g., piped or CI); pass `-u` or `-l` explicitly |
| `SSLError` in output | Self-signed or expired certificate; verify host cert or pass `--insecure` for local testing |
| `Cannot infer report format` | Output file extension is neither `.json` nor `.txt`; pass `--format json` or `--format txt` |
| `No colors` / plain ASCII borders | Output is piped, `--no-color` is passed, or `NO_COLOR` is set |
| Threads clamped lower than requested | `-t` exceeded `50` or exceeded `-n` total requests |

---

## About

AutoTraffic was created by **[Ben Timothy](https://github.com/BenTimothyM)**.

- **GitHub:** https://github.com/BenTimothyM
- **Portfolio:** http://nneb.is-a.dev/

Released under the MIT License. Use it on anything you are allowed to touch.
