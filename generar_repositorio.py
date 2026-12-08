"""Build the Kodi 22 repository published under PECASCUCO/pecascuco.github.io/torrent-directo."""
import argparse
import hashlib
import io
import json
import os
import re
from collections import deque
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
PUBLISH = ROOT / "torrent-directo"
BASE = "https://pecascuco.github.io/torrent-directo/"
REPOSITORY_VERSION = "1.0.1"
OFFICIAL = "https://mirrors.kodi.tv/addons/piers/"
ELEMENTUM = "plugin.video.elementum"
ENGINE_VERSION = "0.1.119"
PLATFORMS = {
    "win64": ("Windows x64", "windows", "windows_x64"),
    "android-arm64": ("Android ARM64", "android", "android_arm64"),
    "android-arm": ("Android ARM 32 bits", "android", "android_arm"),
}
SYSTEM = {"xbmc.addon", "xbmc.python", "xbmc.metadata", "xbmc.gui", "script.module.pil"}


def get(url, headers=None):
    request = Request(url, headers={"User-Agent": "TorrentDirecto-kodi-build", **(headers or {})})
    with urlopen(request, timeout=90) as response:
        return response.read()


def version_key(version):
    return tuple(int(part) for part in re.findall(r"\d+", version))


def unpack_manifest(blob):
    with ZipFile(io.BytesIO(blob)) as archive:
        manifest = next(name for name in archive.namelist()
                        if name.count("/") == 1 and name.endswith("/addon.xml"))
        addon = ET.fromstring(archive.read(manifest))
        assert manifest == f"{addon.attrib['id']}/addon.xml", manifest
        assert archive.testzip() is None, manifest
    return addon


def install_blob(directory, blob):
    addon = unpack_manifest(blob)
    addon_id, version = addon.attrib["id"], addon.attrib["version"]
    target = directory / "packages" / addon_id / f"{addon_id}-{version}.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.read_bytes() != blob:
        target.write_bytes(blob)
    return addon


def has_version(addon, dependency):
    version = version_key(addon.attrib["version"])
    minimum = version_key(dependency.get("version", "0"))
    width = max(len(version), len(minimum))
    return version + (0,) * (width - len(version)) >= minimum + (0,) * (width - len(minimum))


def official_package(addon_id):
    directory = OFFICIAL + addon_id + "/"
    listing = get(directory).decode("utf-8")
    files = set(re.findall(r'href="(' + re.escape(addon_id) + r'-(\d[\w.+~-]*)\.zip)"', listing))
    if not files:
        raise RuntimeError(f"No hay paquetes oficiales para {addon_id}")
    name, _ = max(files, key=lambda match: version_key(match[1]))
    candidates = [PUBLISH / "comun" / "packages" / addon_id / name]
    appdata = os.environ.get("LOCALAPPDATA")
    if appdata:
        packages = (Path(appdata) / "Packages" / "XBMCFoundation.Kodi_4n2hpmxwrvr6p" /
                    "LocalCache" / "Roaming" / "Kodi" / "addons" / "packages")
        candidates.extend((packages / name, packages / name.replace("+", " ")))
    for candidate in candidates:
        if candidate.is_file():
            blob = candidate.read_bytes()
            addon = unpack_manifest(blob)
            if addon.attrib["id"] == addon_id and f"{addon_id}-{addon.attrib['version']}.zip" == name:
                return blob
    print(f"Descargando {name}", flush=True)
    return get(directory + name.replace("+", "%2B"))


def engine_package(variant, asset):
    expected = asset["digest"].removeprefix("sha256:")
    candidates = (
        WORKSPACE / asset["name"],
        PUBLISH / variant / "packages" / ELEMENTUM / f"{ELEMENTUM}-{ENGINE_VERSION}.zip",
    )
    for candidate in candidates:
        if candidate.is_file():
            blob = candidate.read_bytes()
            if hashlib.sha256(blob).hexdigest() == expected:
                return blob
    blob = get(asset["browser_download_url"])
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError(f"El ZIP de Elementum no coincide con su SHA-256: {variant}")
    return blob


def write_index(folder, addons):
    index = ET.Element("addons")
    for addon in sorted(addons, key=lambda node: node.attrib["id"]):
        index.append(addon)
    ET.indent(index)
    data = ET.tostring(index, encoding="utf-8", xml_declaration=True)
    (folder / "addons.xml").write_bytes(data)
    (folder / "addons.xml.sha256").write_text(hashlib.sha256(data).hexdigest(), encoding="ascii")


def write_bootstrap(variant, label, platform):
    addon_id = "repository.torrentdirecto." + variant
    directory_blocks = "".join(
        f"""    <dir>
      <info>{BASE}{directory}/addons.xml</info>
      <checksum verify="sha256">{BASE}{directory}/addons.xml.sha256</checksum>
      <datadir>{BASE}{directory}/packages/</datadir>
    </dir>
"""
        for directory in ("comun", variant)
    )
    manifest = f"""<?xml version="1.0" encoding="UTF-8"?>
<addon id="{addon_id}" name="Torrent Directo - {label}" version="{REPOSITORY_VERSION}" provider-name="PECASCUCO">
  <extension point="xbmc.addon.repository" name="Torrent Directo - {label}">
{directory_blocks}  </extension>
  <extension point="xbmc.addon.metadata">
    <summary lang="es_ES">Repositorio de Torrent Directo para Kodi 22</summary>
    <platform>{platform}</platform>
  </extension>
</addon>
"""
    with ZipFile(PUBLISH / f"{addon_id}-{REPOSITORY_VERSION}.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr(f"{addon_id}/addon.xml", manifest)


def build(addon_file):
    common = PUBLISH / "comun"
    local_kodi_six = WORKSPACE / "script.module.kodi-six-0.1.3.1.zip"
    addons = {}
    pending = deque()

    def add(blob):
        addon = install_blob(common, blob)
        addons[addon.attrib["id"]] = addon
        pending.extend(addon.findall("requires/import"))
        return addon

    main_addon = add(addon_file.read_bytes())
    if main_addon.attrib["id"] != "plugin.video.torrentdirecto":
        raise ValueError("Selecciona un ZIP de Torrent Directo.")
    add((WORKSPACE / "skin.torrentdirecto-1.0.0.zip").read_bytes())
    engine_release = json.loads(get(f"https://api.github.com/repos/elgatito/{ELEMENTUM}/releases/tags/v{ENGINE_VERSION}"))
    assets = {asset["name"]: asset for asset in engine_release["assets"]}
    engine_manifests = {}
    for variant, (label, platform, abi) in PLATFORMS.items():
        name = f"{ELEMENTUM}-{ENGINE_VERSION}.{abi}.zip"
        directory = PUBLISH / variant
        engine = install_blob(directory, engine_package(variant, assets[name]))
        pending.extend(engine.findall("requires/import"))
        write_index(directory, [engine])
        write_bootstrap(variant, label, platform)
        engine_manifests[variant] = engine

    while pending:
        dependency = pending.popleft()
        addon_id = dependency.attrib["addon"]
        if addon_id in SYSTEM or addon_id == ELEMENTUM:
            continue
        if dependency.get("optional") == "true" and addon_id != "script.embuary.info":
            continue
        if addon_id not in addons:
            if addon_id == "script.module.kodi-six" and local_kodi_six.is_file():
                add(local_kodi_six.read_bytes())
            else:
                add(official_package(addon_id))
        if not has_version(addons[addon_id], dependency):
            raise ValueError(f"No hay una versión compatible: {dependency.attrib}")

    write_index(common, addons.values())
    for variant, engine in engine_manifests.items():
        available = {**addons, ELEMENTUM: engine}
        for addon in available.values():
            for dependency in addon.findall("requires/import"):
                addon_id = dependency.attrib["addon"]
                if addon_id not in SYSTEM and dependency.get("optional") != "true":
                    assert addon_id in available and has_version(available[addon_id], dependency), (variant, dependency.attrib)
    print(f"Torrent Directo {main_addon.attrib['version']}: {len(addons)} paquetes comunes, {len(engine_manifests)} motores.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    build(parser.parse_args().zip)

