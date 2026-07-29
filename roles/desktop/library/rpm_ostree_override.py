#!/usr/bin/python

# Copyright: (c) 2026 Pawel Czochanski
# SPDX-License-Identifier: Beerware
# ruff: noqa: E402

from __future__ import annotations

DOCUMENTATION = r"""
---
module: rpm_ostree_override
version_added: "1.0.0"
short_description: Idempotently remove base packages and install replacements
description:
  - Ensures that selected packages are requested as rpm-ostree base removals.
  - Optionally installs replacement layered packages in the same transaction.
  - Reads C(rpm-ostree status --json), so an already staged pending deployment
    is treated as configured and does not cause another transaction.
options:
  remove:
    description:
      - Base packages that should be removed with C(rpm-ostree override remove).
    type: list
    elements: str
    required: true
  install:
    description:
      - Layered packages that should be installed alongside the removal.
    type: list
    elements: str
    default: []
author:
  - Pawel Czochanski
attributes:
  check_mode:
    description: Reports the transaction that would be run without executing it.
    support: full
"""

EXAMPLES = r"""
- name: Replace noopenh264 with OpenH264
  become: true
  rpm_ostree_override:
    remove:
      - noopenh264
    install:
      - openh264
      - mozilla-openh264
  register: openh264_override
  notify: Reboot after rpm-ostree changes
"""

RETURN = r"""
needs_reboot:
  description:
    - Whether a new deployment is required.
    - In check mode, indicates whether one would be staged.
  returned: always
  type: bool
removed:
  description: Base-removal requests added by this invocation.
  returned: always
  type: list
  elements: str
installed:
  description: Package-install requests added by this invocation.
  returned: always
  type: list
  elements: str
command:
  description: Command executed or planned in check mode.
  returned: when changed
  type: list
  elements: str
stdout:
  description: Standard output from rpm-ostree.
  returned: when the command was executed
  type: str
stderr:
  description: Standard error from rpm-ostree.
  returned: when the command was executed
  type: str
"""

import json
from typing import cast

from ansible.module_utils.basic import AnsibleModule


def unique(values: list[str]) -> list[str]:
    """Deduplicate while preserving playbook order."""
    return list(dict.fromkeys(values))


def package_set(value: object, field: str) -> set[str]:
    """Validate and convert a package list from rpm-ostree JSON."""
    if value is None:
        return set()
    if not isinstance(value, list) or not all(
        isinstance(package, str) for package in value
    ):
        raise TypeError(f"'{field}' is not a list of strings")
    return set(cast("list[str]", value))


def parse_status(output: str) -> tuple[set[str], set[str]]:
    """Extract requested removals and packages from rpm-ostree status."""
    raw_status: object = json.loads(output)
    if not isinstance(raw_status, dict):
        raise TypeError("the status document is not an object")
    status = cast("dict[str, object]", raw_status)

    raw_deployments = status.get("deployments")
    if not isinstance(raw_deployments, list) or not raw_deployments:
        raise TypeError("'deployments' is not a non-empty list")

    raw_deployment = raw_deployments[0]
    if not isinstance(raw_deployment, dict):
        raise TypeError("the first deployment is not an object")
    deployment = cast("dict[str, object]", raw_deployment)

    return (
        package_set(
            deployment.get("requested-base-removals"),
            "requested-base-removals",
        ),
        package_set(
            deployment.get("requested-packages"),
            "requested-packages",
        ),
    )


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "remove": {
                "type": "list",
                "elements": "str",
                "required": True,
            },
            "install": {
                "type": "list",
                "elements": "str",
                "default": [],
            },
        },
        supports_check_mode=True,
    )

    remove = unique(cast("list[str]", module.params["remove"]))
    install = unique(cast("list[str]", module.params["install"]))

    if not remove:
        module.fail_json(msg="'remove' must contain at least one package")
        raise AssertionError("AnsibleModule.fail_json did not exit")

    overlap = sorted(set(remove) & set(install))
    if overlap:
        module.fail_json(
            msg="A package cannot be both removed and installed",
            conflicting_packages=overlap,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    rpm_ostree = module.get_bin_path("rpm-ostree", required=True)
    if rpm_ostree is None:
        module.fail_json(msg="Unable to find the rpm-ostree executable")
        raise AssertionError("AnsibleModule.fail_json did not exit")

    rc, stdout, stderr = module.run_command(
        [rpm_ostree, "status", "--json"],
        environ_update={"LC_ALL": "C"},
    )
    if rc != 0:
        module.fail_json(
            msg="Unable to read rpm-ostree status",
            rc=rc,
            stdout=stdout,
            stderr=stderr,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit")

    try:
        current_removals, current_packages = parse_status(stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        module.fail_json(
            msg=f"Unexpected output from 'rpm-ostree status --json': {exc}",
            stdout=stdout,
        )
        raise AssertionError("AnsibleModule.fail_json did not exit") from exc

    missing_removals = [pkg for pkg in remove if pkg not in current_removals]
    missing_packages = [pkg for pkg in install if pkg not in current_packages]
    changed = bool(missing_removals or missing_packages)

    result: dict[str, object] = {
        "changed": changed,
        "needs_reboot": changed,
        "removed": missing_removals,
        "installed": missing_packages,
    }

    if not changed:
        module.exit_json(**result)

    if missing_removals:
        command = [
            rpm_ostree,
            "override",
            "remove",
            *missing_removals,
        ]
        for package in missing_packages:
            command.extend(["--install", package])
    else:
        # A previous or manually staged deployment already contains the base
        # removal. Add only the missing replacement packages.
        command = [
            rpm_ostree,
            "install",
            *missing_packages,
        ]

    result["command"] = command

    if module.check_mode:
        module.exit_json(**result)

    rc, stdout, stderr = module.run_command(
        command,
        environ_update={"LC_ALL": "C"},
    )
    if rc != 0:
        module.fail_json(
            msg="rpm-ostree transaction failed",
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
