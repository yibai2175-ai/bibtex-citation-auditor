"""Allow execution via `python3 -m bibtex_auditor`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
