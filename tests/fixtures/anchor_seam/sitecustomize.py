"""Test-only: point the rebind anchor lookup at a fixture's bare repository.

Never shipped: the installers copy nothing from `tests/`. Python imports this module at
startup only when a test puts this directory on PYTHONPATH, so every subprocess the test
launches (the checker) shares one answer. The fixtures approve `https://github.com/...`
push URLs that no test can reach; this replaces only the URL handed to the isolated
`git ls-remote` (`completion_minor._rb_ls_remote`), so the isolation itself (outside any
repository, empty global config, no system config) still runs. Production code reads none
of these variables.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import json
import os
import sys

_REMOTE = os.environ.get("NEXUS_TEST_ANCHOR_REMOTE")
_LOG = os.environ.get("NEXUS_TEST_ANCHOR_LOG")


def _patch(module: object) -> None:
    original = module._rb_ls_remote

    def _rb_ls_remote(ck: object, ctx: object, url: str, target: str):
        if _LOG:
            with open(_LOG, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"url": url, "target": target}) + "\n")
        return original(ck, ctx, _REMOTE, target)

    module._rb_ls_remote = _rb_ls_remote


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name != "completion_minor":
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.machinery.PathFinder.find_spec(name, path) or importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return None
        loader = spec.loader
        original_exec = loader.exec_module

        def exec_module(module):
            original_exec(module)
            _patch(module)

        loader.exec_module = exec_module
        return spec


if _REMOTE:
    scripts = os.environ.get("NEXUS_TEST_SCRIPTS_DIR")
    if scripts and scripts not in sys.path:
        sys.path.insert(0, scripts)
    sys.meta_path.insert(0, _Finder())
