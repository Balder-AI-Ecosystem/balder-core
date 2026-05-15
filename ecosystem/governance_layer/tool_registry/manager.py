import importlib.util
import json
import logging
from pathlib import Path
from typing import Dict, Any, List

class PluginManager:
    """The dynamic registry for JARVIS agents/plugins. 
    Enables self-evolution without modifying the core kernel."""
    
    def __init__(self, plugins_dir: Path):
        self.plugins_dir = plugins_dir
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.registry: Dict[str, Any] = {}
        self.logger = logging.getLogger("PluginManager")

    def load_plugins(self):
        """Scans the plugins directory and loads all valid manifests."""
        self.logger.info(f"Scanning plugins in {self.plugins_dir}")
        for plugin_folder in self.plugins_dir.iterdir():
            if plugin_folder.is_dir():
                manifest_path = plugin_folder / "manifest.json"
                if manifest_path.exists():
                    self._register_plugin(plugin_folder, manifest_path)

    def _register_plugin(self, folder: Path, manifest_path: Path):
        try:
            with manifest_path.open("r") as f:
                manifest = json.load(f)
            
            name = manifest["name"]
            entry_point = folder / manifest["entry_point"]
            
            # Dynamic import
            spec = importlib.util.spec_from_file_location(name, entry_point)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            
            self.registry[name] = {
                "manifest": manifest,
                "module": module,
                "instance": getattr(module, "get_instance")() if hasattr(module, "get_instance") else None
            }
            self.logger.info(f"Successfully loaded plugin: {name} v{manifest['version']}")
        except Exception as e:
            self.logger.error(f"Failed to load plugin at {folder}: {e}")

    def get_plugin(self, name: str):
        return self.registry.get(name)

    def list_capabilities(self) -> List[str]:
        caps = []
        for p in self.registry.values():
            caps.extend(p["manifest"].get("capability", []))
        return list(set(caps))
