"""Inspect Paper plugin descriptors without loading any JARs."""

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

import yaml


METADATA_LIMIT = 256 * 1024
JAR_LIMIT = 256 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9._+/-]{1,100}")
VERSION = re.compile(r"[A-Za-z0-9._+()/-]{1,100}")


class InvalidDescriptor(ValueError):
    pass


class DescriptorLoader(yaml.BaseLoader):
    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node)
            if not isinstance(key, str) or key in result:
                raise InvalidDescriptor("duplicate or non-text YAML key")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


@dataclass(frozen=True)
class Plugin:
    archive: str
    name: str
    version: str
    descriptor: str
    provides: list[str]
    required: list[str]
    optional: list[str]
    commands: list[str]


def mapping(value: object) -> dict:
    if isinstance(value, dict):
        return value
    if value is None or value == "":
        return {}
    raise InvalidDescriptor("expected a descriptor mapping")


def names(value: object, *, scalar: bool = False) -> set[str]:
    if value is None:
        return set()
    if scalar and isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(item, str) and IDENTIFIER.fullmatch(item) for item in value):
        raise InvalidDescriptor("invalid name, dependency or command list")
    return set(value)


def document(archive: zipfile.ZipFile, descriptor: str) -> dict:
    entries = [entry for entry in archive.infolist() if entry.filename == descriptor]
    if len(entries) != 1 or entries[0].file_size > METADATA_LIMIT:
        raise InvalidDescriptor("duplicate or oversized descriptor entry")
    with archive.open(entries[0]) as source:
        payload = source.read(METADATA_LIMIT + 1)
    if len(payload) > METADATA_LIMIT:
        raise InvalidDescriptor("oversized descriptor")
    text = payload.decode("utf-8-sig")
    for event in yaml.parse(text, Loader=yaml.BaseLoader):
        if getattr(event, "anchor", None):
            raise InvalidDescriptor("YAML anchors and aliases are unsupported")
    return mapping(yaml.load(text, Loader=DescriptorLoader))


def inspect(path: Path) -> Plugin:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > JAR_LIMIT:
        raise InvalidDescriptor("expected an unlinked JAR of at most 256 MiB")
    try:
        with zipfile.ZipFile(path) as archive:
            entries = set(archive.namelist())
            descriptor = next((name for name in ("paper-plugin.yml", "plugin.yml") if name in entries), None)
            if descriptor is None:
                raise InvalidDescriptor("no Paper or Bukkit descriptor at the archive root")
            data = document(archive, descriptor)
    except (OSError, EOFError, UnicodeError, yaml.YAMLError, zipfile.BadZipFile, RuntimeError, zlib.error) as error:
        raise InvalidDescriptor("could not read the archive or its descriptor") from error

    name, version = data.get("name"), data.get("version")
    if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
        raise InvalidDescriptor("plugin name is missing or invalid")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise InvalidDescriptor("plugin version is missing or invalid")

    commands = set()
    if descriptor == "paper-plugin.yml":
        groups = mapping(data.get("dependencies"))
        required, optional = set(), set()
        for scope in ("bootstrap", "server"):
            for dependency, spec in mapping(groups.get(scope)).items():
                checked = names([dependency])
                flag = str(mapping(spec).get("required", "true")).lower()
                if flag not in {"true", "false"}:
                    raise InvalidDescriptor("Paper dependency required flag must be true or false")
                (required if flag == "true" else optional).update(checked)
    else:
        required = names(data.get("depend"))
        optional = names(data.get("softdepend"))
        for command, spec in mapping(data.get("commands")).items():
            commands.update(names([command]))
            commands.update(names(mapping(spec).get("aliases"), scalar=True))
    return Plugin(path.name, name, version, descriptor, sorted(names(data.get("provides"))),
                  sorted(required), sorted(optional - required), sorted({command.lower() for command in commands}))


def inventory(folder: Path) -> dict:
    if not folder.is_dir():
        raise ValueError("specify a directory of plugin JAR files")
    paths = sorted((path for path in folder.iterdir() if path.suffix.casefold() == ".jar"), key=lambda path: path.name.casefold())
    if len(paths) > 500:
        raise ValueError("the directory contains more than 500 JAR files")
    plugins = []
    issues = []
    for path in paths:
        try:
            plugins.append(inspect(path))
        except (InvalidDescriptor, OSError) as error:
            message = str(error) if isinstance(error, InvalidDescriptor) else "could not read the archive"
            issues.append({"type": "unreadable-jar", "jar": path.name, "detail": message})

    providers = defaultdict(set)
    commands = defaultdict(set)
    for plugin in plugins:
        for name in [plugin.name, *plugin.provides]:
            providers[name].add(plugin.archive)
        for command in plugin.commands:
            commands[command].add(plugin.archive)
    for plugin in plugins:
        for name in plugin.required:
            if name not in providers:
                issues.append({"type": "missing-required-plugin", "jar": plugin.archive, "name": name})
    for kind, group in (("duplicate-provider", providers), ("command-overlap", commands)):
        for name, jars in sorted(group.items()):
            if len(jars) > 1:
                issues.append({"type": kind, "name": name, "jars": sorted(jars)})
    return {"plugins": [asdict(plugin) for plugin in plugins], "issues": issues}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugins", type=Path)
    args = parser.parse_args()
    try:
        result = inventory(args.plugins)
    except ValueError as error:
        print(f"plugin-inventory: {error}", file=sys.stderr)
        return 2
    except OSError:
        print("plugin-inventory: could not read the plugin directory", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
