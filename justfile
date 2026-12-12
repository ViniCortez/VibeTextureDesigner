set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]
set quiet := true

# List project recipes.
default:
    just --list

# Build the debug CLI.
build:
    cargo build

# Build the optimized CLI.
release:
    cargo build --release

# Run all tests.
test:
    cargo test

# Check formatting and lints.
check:
    cargo fmt --check
    cargo clippy --all-targets -- -D warnings

# Format source files.
fmt:
    cargo fmt

# Create the Python environment used by the tools.
python-deps:
    if (!(Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
    & '.\.venv\Scripts\python.exe' -m pip install --disable-pip-version-check numpy pillow numba

# Download every scanned material of library/scans.json into the local cache (about 700 MB at 2k).
fetch-scans res="2k":
    & '.\.venv\Scripts\python.exe' tools/vtd_scans.py fetch-all --res {{res}}
