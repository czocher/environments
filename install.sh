#!/usr/bin/env bash

set -euo pipefail

trap 'exit 130' INT

if ! command -v ansible-playbook &> /dev/null; then
  sudo rpm-ostree install ansible --idempotent --allow-inactive --apply-live
fi

ansible-galaxy collection install --requirements-file requirements.yaml
ansible-playbook setup.yaml --diff -K -i hosts.yaml
