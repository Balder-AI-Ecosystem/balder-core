from pathlib import Path

from ecosystem.config.settings import get_settings
from ecosystem.memory.library import ExternalBrainLibrary, LibraryDocument, LocalKnowledgeLibrary


class KnowledgeBase:
    def __init__(self, root: Path | None = None, external_root: Path | None = None) -> None:
        self.local_library = LocalKnowledgeLibrary(root=root)
        self.external_library = ExternalBrainLibrary(root=external_root)

    def search(self, query: str, *, top_k: int | None = None) -> list[LibraryDocument]:
        settings = get_settings()
        limit = top_k or settings.max_context_files
        hits = self.local_library.search(query, top_k=limit) + self.external_library.search(query, top_k=limit)
        hits.sort(key=lambda item: (item.score, 1 if item.source == "local" else 0), reverse=True)
        return hits[:limit]

    def build_context(self, query: str, *, top_k: int | None = None) -> str:
        hits = self.search(query, top_k=top_k)
        if not hits:
            return ""

        blocks = []
        for hit in hits:
            header = f"[SOURCE] {hit.source}:{hit.path} | zone={hit.zone} | score={hit.score}"
            blocks.append(f"{header}\n{hit.text}")
        return "\n\n".join(blocks)

    def status(self) -> dict:
        local_status = self.local_library.status()
        external_status = self.external_library.status()
        zones = {
            **{f"local.{zone}": count for zone, count in local_status["zones"].items()},
            **{f"external_brain.{zone}": count for zone, count in external_status["zones"].items()},
        }
        return {
            "root": str(self.local_library.root),
            "documents": local_status["documents"] + external_status["documents"],
            "zones": zones,
            "roots": {
                "local": local_status["root"],
                "external_brain": external_status["root"],
            },
            "sources": {
                "local": local_status,
                "external_brain": external_status,
            },
        }
