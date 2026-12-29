"""`python -m aco`: `aco` that refuses to answer when it loaded a mix of two installs."""

import importlib
from types import ModuleType

from aco import installed_code

_FIRST_READ = installed_code.first_read()

cli: ModuleType = importlib.import_module("aco.cli")

raise SystemExit(cli.run_unless_changed(installed_code.changed_since(_FIRST_READ)))
