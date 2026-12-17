"""Local JSON store for groups, participants and assignments.

One file, plain JSON, written atomically with a backup copy. A
corrupt main file falls back to the backup instead of silently
wiping every group. Reads and writes reload from disk first, so two
processes sharing the file do not lose each other's updates. The
path comes from SANTA_STORE, and tests point it at a temporary file.
"""

from __future__ import annotations

import json
import os
import threading


DEFAULT_PATH = ".secret-santa-store.json"


class Store:
    def __init__(self, path=None):
        self.path = path or os.getenv("SANTA_STORE") or DEFAULT_PATH
        self._lock = threading.Lock()
        self.data = {"groups": {}}
        self.load()

    def _read_file(self, path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
        except (OSError, ValueError):
            return None
        if isinstance(loaded, dict) and isinstance(loaded.get("groups"), dict):
            return loaded
        return None

    def load(self):
        loaded = self._read_file(self.path)
        if loaded is None:
            loaded = self._read_file(self.path + ".bak")
        if loaded is not None:
            self.data = loaded
        return self.data

    def _reload(self):
        loaded = self._read_file(self.path)
        if loaded is None:
            loaded = self._read_file(self.path + ".bak")
        if loaded is not None:
            self.data = loaded

    def save(self):
        tmp = self.path + ".tmp" + str(os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        try:
            with open(self.path, "r", encoding="utf-8") as src:
                content = src.read()
            with open(self.path + ".bak", "w", encoding="utf-8") as dst:
                dst.write(content)
        except OSError:
            pass

    @property
    def groups(self):
        return self.data["groups"]

    def get_group(self, code):
        if not code:
            return None
        with self._lock:
            self._reload()
            return self.groups.get(code.strip().upper())

    def all_groups(self):
        with self._lock:
            self._reload()
            return list(self.groups.values())

    def delete_group(self, code):
        with self._lock:
            self._reload()
            removed = self.groups.pop((code or "").strip().upper(), None)
            if removed is not None:
                self.save()
            return removed

    def get_pending(self, sender_id):
        with self._lock:
            self._reload()
            return self.data.get("pending", {}).get(sender_id)

    def set_pending(self, sender_id, pending):
        with self._lock:
            self._reload()
            self.data.setdefault("pending", {})[sender_id] = pending
            self.save()

    def clear_pending(self, sender_id):
        with self._lock:
            self._reload()
            if sender_id in self.data.get("pending", {}):
                del self.data["pending"][sender_id]
                self.save()

    def put_group(self, group):
        with self._lock:
            self._reload()
            self.groups[group["code"]] = group
            self.save()
            return group
