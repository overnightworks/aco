"""`python -m aco`: `aco` that refuses to answer when it loaded a mix of two installs."""

import importlib

from aco import installed_code

_FIRST_READ = installed_code.first_read()

cli = importlib.import_module("aco.cli")

raise SystemExit(cli.run_unless_changed(installed_code.changed_since(_FIRST_READ)))
