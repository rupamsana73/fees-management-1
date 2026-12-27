#!/usr/bin/env python
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fee_management_project.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Make sure it is installed and available "
            "on your PYTHONPATH."
        ) from exc
    # Render runs collectstatic before migrations. Never wait on local or CI calls.
    if os.getenv("RENDER_SERVICE_ID") == "srv-dahfd52fngtc739914t0" and sys.argv[1:2] == ["collectstatic"]:
        from release_gate import wait_for_ci
        wait_for_ci(os.getenv("RENDER_GIT_COMMIT"))
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
