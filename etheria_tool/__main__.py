from pathlib import Path

from .diagnostics import capture_errors


if __name__ == "__main__":
    capture_errors(Path(__file__).resolve().parents[1] / "automation-runs")
    from .gui import main
    main()
