# Environments

Ansible playbook designed to scaffold my desktop environment.

## Installation

Clone the repository and run the installer:

```shell
git clone https://github.com/Czocher/environments
cd environments
./install.sh
```

The installer installs Ansible when needed, installs the collections from
`requirements.yaml`, and runs the desktop role.

## Configuration

The desktop role targets Fedora Atomic desktops and must run as the user it
configures. The Downloads cleanup timer runs daily, catches up after a missed
run, and removes all contents, including hidden entries.

## License

[Beerware](https://github.com/Czocher/environments/blob/master/LICENSE)
