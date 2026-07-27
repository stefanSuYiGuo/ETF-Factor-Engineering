# Project Guidance

This repository contains a simplified educational investment demo. It is not an official Goldman Sachs implementation and must not be described as one.

## Data boundaries

- Never modify files in `data/raw`.
- Keep manually maintained data in `data/manual`.
- Keep generated datasets in `data/processed`.
- Keep offline data-download and preparation scripts in `scripts`.
- Data-download scripts must never run as part of the Streamlit application.
- Streamlit must read prepared local CSV files.

## Implementation rules

- Use project-relative paths built with `pathlib`.
- Do not use hard-coded personal or absolute paths.
- Deterministic Python code must calculate factors, rankings, and portfolios.
- AI may explain deterministic results, but it must not calculate, alter, or invent factor results.
- Do not begin a new development phase without explicit user instruction.
