[default]
default:
    @just --list

run:
    #!/usr/bin/env bash
    uv run desktop-agent run -c config_silver.py
