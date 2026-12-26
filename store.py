"""Small JSON lists on disk: memories and reminders."""
import json
import os
import threading
import time
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.items = []
        except ValueError:
            os.replace(self.path, self.path.with_suffix(".corrupt"))
            self.items = []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.items, indent=2, ensure_ascii=False), encoding="utf-8")
        os.chmod(temp, 0o600)
        os.replace(temp, self.path)

    def all(self):
        with self.lock:
            return [dict(item) for item in self.items]

    def add(self, **fields):
        with self.lock:
            item = {"id": max([i["id"] for i in self.items], default=0) + 1,
                    "created": time.time(), **fields}
            self.items.append(item)
            self._save()
            return dict(item)

    def edit(self, item_id, **fields):
        with self.lock:
            for item in self.items:
                if item["id"] == item_id:
                    item.update(fields)
                    self._save()
                    return True
        return False

    def delete(self, item_id):
        with self.lock:
            kept = [i for i in self.items if i["id"] != item_id]
            found = len(kept) != len(self.items)
            self.items = kept
            if found:
                self._save()
            return found

    def pop_due(self, now):
        with self.lock:
            due = [i for i in self.items if i["due"] <= now]
            if due:
                self.items = [i for i in self.items if i["due"] > now]
                self._save()
            return due
