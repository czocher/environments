#!/usr/bin/python

# Copyright: (c) 2026 Pawel Czochanski
# SPDX-License-Identifier: Beerware
# ruff: noqa: E402

from __future__ import annotations

DOCUMENTATION = r"""
---
module: flatpak_override
version_added: "1.0.0"
short_description: Idempotently configure global Flatpak overrides
description:
  - Ensures that global Flatpak filesystem and environment overrides exist.
  - Reads the current override configuration before applying missing values.
options:
  method:
    description:
      - Flatpak installation to configure.
    type: str
    choices:
      - user
      - system
    default: user
  filesystem:
    description:
      - Filesystem permissions to add to the override.
    type: list
    elements: str
    default: []
  environment:
    description:
      - Environment variables to set in the override.
    type: dict
    default: {}
author:
  - Pawel Czochanski
attributes:
  check_mode:
    description: Reports the override command without executing it.
    support: full
"""

EXAMPLES = r"""
- name: Configure Flatpak theme overrides
  flatpak_override:
    method: user
    filesystem:
      - xdg-config/gtk-3.0:ro
    environment:
      GTK_THEME: Adwaita:dark
"""

RETURN = r"""
added_filesystems:
  description: Filesystem permissions missing from the previous configuration.
  returned: always
  type: list
  elements: str
updated_environment:
  description: Environment values changed by this invocation.
  returned: always
  type: dict
command:
  description: Command executed or planned in check mode.
  returned: when changed
  type: list
  elements: str
stdout:
  description: Standard output from Flatpak.
  returned: when the override command was executed
  type: str
stderr:
  description: Standard error from Flatpak.
  returned: when the override command was executed
  type: str
"""

import configparser
from typing import NamedTuple, cast

from ansible.module_utils.basic import AnsibleModule


class OverrideState(NamedTuple):
    """Flatpak override values relevant to this module."""

    filesystems: frozenset[str]
    environment: dict[str, str]


def unique(values: list[str]) -> list[str]:
    """Deduplicate while preserving playbook order."""
    return list(dict.fromkeys(values))


def parse_override_output(output: str) -> OverrideState:
    """Parse the INI-like output of ``flatpak override --show``."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str

    try:
        parser.read_string(output)
    except configparser.Error as exc:
        raise ValueError(f"invalid Flatpak override output: {exc}") from exc

    filesystem_value = parser.get("Context", "filesystems", fallback="")
    filesystems = frozenset(value for value in filesystem_value.split(";") if value)
    environment = (
        dict(parser.items("Environment")) if parser.has_section("Environment") else {}
    )
    return OverrideState(filesystems, environment)


def build_override_command(
    flatpak: str,
    method: str,
    filesystems: list[str],
    environment: dict[str, str],
) -> list[str]:
    """Build a Flatpak override command for missing values."""
    command = [flatpak, "override", f"--{method}"]
    command.extend(f"--filesystem={value}" for value in filesystems)
    command.extend(f"--env={name}={value}" for name, value in environment.items())
    return command


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "method": {
                "type": "str",
                "choices": ["user", "system"],
                "default": "user",
            },
            "filesystem": {
                "type": "list",
                "elements": "str",
                "default": [],
            },
            "environment": {
                "type": "dict",
                "default": {},
            },
        },
        supports_check_mode=True,
    )

    method = cast("str", module.params["method"])
    filesystems = unique(cast("list[str]", module.params["filesystem"]))
    raw_environment = cast("dict[object, object]", module.params["environment"])

    if not filesystems and not raw_environment:
        module.fail_json(
            msg="'filesystem' or 'environment' must contain at least one value"
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    invalid_filesystems = [value for value in filesystems if not value]
    if invalid_filesystems:
        module.fail_json(msg="Filesystem overrides cannot be empty")
        raise AssertionError("AnsibleModule.fail_json did not exit")

    invalid_environment = [
        name
        for name, value in raw_environment.items()
        if not isinstance(name, str)
        or not name
        or "=" in name
        or not isinstance(value, str)
    ]
    if invalid_environment:
        module.fail_json(
            msg="Environment names and values must be strings, and names "
            "cannot be empty or contain '='",
            invalid_environment=invalid_environment,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    environment = cast("dict[str, str]", raw_environment)
    flatpak = module.get_bin_path("flatpak", required=True)
    if flatpak is None:
        module.fail_json(msg="Unable to find the flatpak executable")
        raise AssertionError("AnsibleModule.fail_json did not exit")

    rc, stdout, stderr = module.run_command(
        [flatpak, "override", f"--{method}", "--show"],
        environ_update={"LC_ALL": "C"},
    )
    if rc != 0:
        module.fail_json(
            msg="Unable to read Flatpak overrides",
            rc=rc,
            stdout=stdout,
            stderr=stderr,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    try:
        current = parse_override_output(stdout)
    except ValueError as exc:
        module.fail_json(msg=str(exc), stdout=stdout)
        raise AssertionError("AnsibleModule.fail_json did not exit") from exc

    missing_filesystems = [
        value for value in filesystems if value not in current.filesystems
    ]
    changed_environment = {
        name: value
        for name, value in environment.items()
        if current.environment.get(name) != value
    }
    changed = bool(missing_filesystems or changed_environment)
    result: dict[str, object] = {
        "changed": changed,
        "added_filesystems": missing_filesystems,
        "updated_environment": changed_environment,
    }

    if not changed:
        module.exit_json(**result)

    command = build_override_command(
        flatpak,
        method,
        missing_filesystems,
        changed_environment,
    )
    result["command"] = command

    if module.check_mode:
        module.exit_json(**result)

    rc, stdout, stderr = module.run_command(
        command,
        environ_update={"LC_ALL": "C"},
    )
    if rc != 0:
        module.fail_json(
            msg="Unable to configure Flatpak overrides",
            rc=rc,
            stdout=stdout,
            stderr=stderr,
            **result,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    result.update(stdout=stdout, stderr=stderr)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
