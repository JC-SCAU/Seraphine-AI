"""Bundled-first references, atomic background refresh, no player import workflow."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import uuid
from app.ai.guide import bundled_data, read_json


def version_key(value):
    try:
        return tuple(int(part) for part in str(value).split("."))
    except ValueError:
        return ()


class ReferenceStore:
    def __init__(self, root=None):
        self.root = Path(root or Path(os.getenv("APPDATA", str(Path.home()))) / "Seraphine-AI" / "references")

    def load(self):
        bundled = bundled_data()
        try:
            pointer = read_json(self.root / "current.json")
            folder = (self.root / pointer["folder"]).resolve()
            if not folder.is_relative_to(self.root.resolve()):
                return bundled
            data = self.read_folder(folder)
            if data["manifest"].get("contentVersion", 1) < bundled["manifest"].get("contentVersion", 1):
                return bundled
            if version_key(data["manifest"]["ddragonVersion"]) < version_key(bundled["manifest"]["ddragonVersion"]):
                return bundled
            # Upgrades may add inventory metadata unavailable in old caches.
            if "inventory" not in data and "inventory" in bundled:
                data["inventory"] = bundled["inventory"]
            return data
        except (OSError, ValueError, KeyError, TypeError):
            return bundled

    @staticmethod
    def read_folder(folder):
        data = {name: read_json(folder / f"{name}.json") for name in ("champions", "items", "mayhem", "manifest")}
        if (folder / "inventory.json").exists():
            data["inventory"] = read_json(folder / "inventory.json")
        if data["manifest"].get("schemaVersion") != 1 or len(data["champions"]) < 150 or len(data["items"]) < 100:
            raise ValueError("Incomplete reference snapshot")
        if data["manifest"]["counts"]["champions"] != len(data["champions"]):
            raise ValueError("Reference count mismatch")
        if not data["mayhem"].get("augments"):
            raise ValueError("Missing augment references")
        return data

    def refresh(self, force=False, builder=None):
        self.root.mkdir(parents=True, exist_ok=True)
        attempt = self.root / "last-check.json"
        try:
            if not force and time.time() - read_json(attempt)["time"] < 86400:
                return None
        except (OSError, ValueError, KeyError, TypeError):
            pass
        attempt.write_text(json.dumps({"time": time.time()}), encoding="utf-8")
        if builder is None:
            from scripts.update_guide_data import build
            builder = build
        # Unique staging directories prevent readers observing a partially refreshed dataset.
        relative = Path("snapshots") / uuid.uuid4().hex
        destination = self.root / relative
        builder(self.root / "raw", destination, refresh=True)
        data = self.read_folder(destination)
        if version_key(data["manifest"]["ddragonVersion"]) < version_key(bundled_data()["manifest"]["ddragonVersion"]):
            return None
        temporary = self.root / "current.tmp"
        temporary.write_text(json.dumps({"folder": relative.as_posix()}), encoding="utf-8")
        temporary.replace(self.root / "current.json")
        return data
