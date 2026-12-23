set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]
set quiet := true

# The Python environment of the tools, on Linux, macOS and Windows.
python := if os_family() == "windows" { '.\.venv\Scripts\python.exe' } else { '.venv/bin/python' }

# List project recipes.
default:
    just --list

# Build the debug CLI.
build:
    cargo build

# Build the optimized CLI.
release:
    cargo build --release

# Run all tests (Rust CLI and Python tools).
test:
    cargo test
    {{python}} -m pytest tests -q

# Check formatting and lints.
check:
    cargo fmt --check
    cargo clippy --all-targets -- -D warnings

# Format source files.
fmt:
    cargo fmt

# Create the Python environment used by the tools.
[windows]
python-deps:
    if (!(Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
    {{python}} -m pip install --disable-pip-version-check numpy pillow numba pytest

# Create the Python environment used by the tools.
[unix]
python-deps:
    test -x .venv/bin/python || python3 -m venv .venv
    {{python}} -m pip install --disable-pip-version-check numpy pillow numba pytest

# Download every scanned material of library/scans.json into the local cache (about 700 MB at 2k).
fetch-scans res="2k":
    {{python}} tools/vtd_scans.py fetch-all --res {{res}}

# Rebuild the trained props and compare them with their stored numbers (tools/vtd_regress.py).
regress *args:
    {{python}} tools/vtd_regress.py {{args}}
