"""Resolve the two solar branches from the same YAML used by acquisition."""
import os
from pathlib import Path
import yaml


class _UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError("duplicate YAML key")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


class SolarConfigurationError(ValueError):
    pass


def solar_branches():
    branches = {}
    for name in ("CFG_MEATROL1", "CFG_MEATROL2"):
        path, section = os.getenv(name), os.getenv(name + "_SECTION")
        if not path or not section:
            raise SolarConfigurationError("Missing solar configuration: " + name + " and section required")
        try:
            root = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_UniqueLoader)
            cfg = root["medidores"][section]
            device = cfg["id_device"]
            gateway = cfg["gateway"]["gateway_id"]
            if type(device) is not int or device <= 0 or type(gateway) is not int or gateway <= 0:
                raise ValueError("invalid identity")
            if cfg.get("device", {}).get("device_id", device) != device or device in branches:
                raise ValueError("conflicting device identity")
            if cfg.get("enabled", True) is False:
                raise ValueError("branch disabled")
            registers = cfg["registers"]
            def unit(alias):
                matches = [r["unit"] for r in registers if r.get("alias") == alias and "unit" in r]
                if len(matches) != 1 or type(matches[0]) is not int or matches[0] <= 0:
                    raise ValueError("missing or ambiguous " + alias)
                return matches[0]
            branches[device] = {"gateway": gateway, "power": unit("PTotal"), "energy": unit("kWh_totalExp")}
        except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError, ValueError) as exc:
            raise SolarConfigurationError("Invalid solar configuration: " + name) from exc
    return branches
