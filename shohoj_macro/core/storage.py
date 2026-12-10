"""
Macro File Storage, JSON Serialization & Macro Library Indexer
Saves and loads native .shj (Shohoj Macro) files with author metadata and schema versioning.
"""

import json
import os
import re
import time
from datetime import datetime
from shohoj_macro.version import (
    __app_name__,
    __version__,
    __author__,
    __username__,
    __file_format_version__,
)
from shohoj_macro.core.events import MacroEvent


class MacroStorage:
    """Handles .shj file persistence and library management."""

    _STEP_TAG_RE = re.compile(r"^\s*\[\s*step\s*(\d+)\s*\]", re.IGNORECASE)

    @classmethod
    def detect_macro_steps(cls, events: list, metadata: dict = None) -> int:
        """
        Determines the number of steps in a macro.
        Checks explicit metadata ('steps', 'step_count', 'stages') first;
        otherwise counts '[Step N]' stage transitions in event comments (defaults to 1).
        """
        if isinstance(metadata, dict):
            for key in ("steps", "step_count", "stages"):
                val = metadata.get(key)
                if val is not None:
                    try:
                        parsed = int(val)
                        if parsed >= 1:
                            return parsed
                    except (TypeError, ValueError):
                        pass

        current_no = None
        stages = 0
        for ev in events or []:
            comment = ev.get("comment", "") if isinstance(ev, dict) else (getattr(ev, "comment", "") or "")
            m = cls._STEP_TAG_RE.match(comment or "")
            if m:
                no = int(m.group(1))
                if current_no is None:
                    stages = 1
                    current_no = no
                elif no != current_no:
                    stages += 1
                    current_no = no
        return max(1, stages)

    @staticmethod
    def get_default_library_dir() -> str:
        """Returns standard user document path for Shohoj Macro."""
        user_docs = os.path.expanduser("~/Documents")
        path = os.path.join(user_docs, "Shohoj Macro")
        os.makedirs(path, exist_ok=True)
        return path

    @classmethod
    def save_macro_to_file(
        cls,
        filepath: str,
        events: list[MacroEvent],
        name: str = "Untitled Macro",
        description: str = "",
        tags: list[str] = None,
        default_loops: int = 1,
        default_speed: float = 1.0,
        steps: int = None,
    ) -> bool:
        """Serializes macro event list to .shj JSON file."""
        if not filepath.endswith(".shj"):
            filepath += ".shj"

        detected_steps = steps if (steps is not None and steps >= 1) else cls.detect_macro_steps(events)

        payload = {
            "metadata": {
                "app": __app_name__,
                "app_version": __version__,
                "author": f"{__author__} ({__username__})",
                "format_version": __file_format_version__,
                "name": name,
                "description": description,
                "tags": tags or [],
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "event_count": len(events),
                "steps": detected_steps,
                "default_loops": default_loops,
                "default_speed": default_speed,
            },
            "events": [e.to_dict() for e in events],
        }

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            return True
        except Exception as err:
            print(f"Error saving macro: {err}")
            return False

    @classmethod
    def load_macro_from_file(cls, filepath: str) -> tuple[list[MacroEvent], dict]:
        """Loads .shj file and returns (event_list, metadata_dict)."""
        if not os.path.isfile(filepath):
            raise FileNotFoundError(f"Macro file not found: {filepath}")

        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        metadata = data.get("metadata", {})
        raw_events = data.get("events", [])
        events = [MacroEvent.from_dict(item) for item in raw_events]
        return events, metadata

    @classmethod
    def list_library_macros(cls) -> list[dict]:
        """Scans the default library directory and workspace root for available .shj macro files."""
        search_dirs = [cls.get_default_library_dir(), os.getcwd()]
        results = []
        seen_paths = set()

        for search_dir in search_dirs:
            if not os.path.exists(search_dir):
                continue
            # Scan top-level files in search_dir first, then walk
            for root, _, files in os.walk(search_dir):
                # Don't recurse into .git, venv, build, dist or node_modules
                if any(ignored in root.lower() for ignored in [".git", "venv", ".venv", "build", "dist", "node_modules", ".cache"]):
                    continue
                for file in files:
                    if file.endswith(".shj"):
                        full_path = os.path.abspath(os.path.join(root, file))
                        if full_path in seen_paths:
                            continue
                        seen_paths.add(full_path)
                        try:
                            with open(full_path, "r", encoding="utf-8") as f:
                                data = json.load(f)
                            meta = data.get("metadata", {})
                            raw_ev = data.get("events", [])
                            results.append({
                                "path": full_path,
                                "filename": file,
                                "name": meta.get("name", file[:-4]),
                                "description": meta.get("description", ""),
                                "event_count": meta.get("event_count", len(raw_ev)),
                                "steps": cls.detect_macro_steps(raw_ev, meta),
                                "tags": meta.get("tags", []),
                                "updated_at": meta.get("updated_at", ""),
                            })
                        except Exception:
                            results.append({
                                "path": full_path,
                                "filename": file,
                                "name": file[:-4],
                                "description": "Corrupted or invalid file",
                                "event_count": 0,
                                "tags": [],
                                "updated_at": "",
                            })

        return sorted(results, key=lambda x: x["name"])
