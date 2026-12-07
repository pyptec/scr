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
            # El contrato anterior «energy» permanece asociado a EPExp.
            if any(r.get("alias") == "kWh_total" for r in registers):
                branches[device]["positive_energy"] = unit("kWh_total")
                branches[device]["reverse_energy"] = branches[device]["energy"]
        except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError, ValueError) as exc:
            raise SolarConfigurationError("Invalid solar configuration: " + name) from exc
    production_files = {Path(os.getenv(name, '')).name.lower() for name in ('CFG_MEATROL1', 'CFG_MEATROL2')}
    production_db = os.getenv('SAMEE_DB_PATH', '').replace('\\', '/').lower() == '/home/pi/samee200-paneles/scr/data/samee100.db'
    if os.getenv("SAMEE_SOLAR_SITE", "").strip().lower() == "alkosto" or production_db or production_files == {'meatrolme337.yml', 'meatrolme3372.yml'}:
        if set(branches) != {60, 61} or any(b["gateway"] != 17 or b.get("positive_energy") != 100 or b["energy"] != 104 or b["power"] != 61 for b in branches.values()):
            raise SolarConfigurationError("Alkosto requiere gateway 17, dispositivos 60 y 61 y unidades 61/100/104")
    return branches
