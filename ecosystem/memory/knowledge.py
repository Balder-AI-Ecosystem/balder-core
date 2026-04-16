from pathlib import Path

from ecosystem.memory.grounding import GroundingJudge
from ecosystem.config.settings import get_settings
from ecosystem.memory.library import ExternalBrainLibrary, LibraryDocument, LocalKnowledgeLibrary
from ecosystem.memory.router import KnowledgeRoute, KnowledgeRouter


class KnowledgeBase:
    def __init__(self, root: Path | None = None, external_root: Path | None = None) -> None:
        self.local_library = LocalKnowledgeLibrary(root=root)
        self.external_library = ExternalBrainLibrary(root=external_root)
        self.router = KnowledgeRouter()
        self.grounding_judge = GroundingJudge()
        self.knowledge_conflict_score = 0.0
        self.last_query_plan: dict = {}
        self.last_grounding_contract: dict = {}

    def route(
        self,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
    ) -> KnowledgeRoute:
        route = self.router.route(query, top_k=top_k, profile_id=profile_id)
        self.last_query_plan = route.to_dict()
        return route

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
    ) -> list[LibraryDocument]:
        settings = get_settings()
        route = self.route(query, top_k=top_k, profile_id=profile_id)
        limit = top_k or route.budget.max_context_budget or settings.max_context_files
        depth = max(limit, route.budget.retrieval_depth_budget)
        use_hybrid = route.budget.allows("graph_awareness") or route.budget.allows("cross_lane_expansion")

        local_hits = self.local_library.search(query, top_k=depth)
        external_hits: list[LibraryDocument] = []
        for lane in route.lane_order:
            external_hits.extend(
                self.external_library.search(
                    query,
                    top_k=depth,
                    lane=lane,
                    use_hybrid=use_hybrid,
                )
            )

        hits = self._dedupe_hits(local_hits + external_hits)
        rerank_budget = max(limit, route.budget.rerank_budget)
        hits.sort(key=lambda item: item.score, reverse=True)
        if len(hits) > rerank_budget:
            hits = hits[:rerank_budget]
        reranked = self._rerank_hits(hits, route)

        max_local = max((h.score for h in reranked if h.source == "local"), default=0.0)
        max_external = max((h.score for h in reranked if h.source == "external_brain"), default=0.0)
        if external_hits:
            baseline = max(max_local, max_external, 1.0)
            self.knowledge_conflict_score = min(1.0, max(0.0, (max_external - max_local) / baseline))
        else:
            self.knowledge_conflict_score = 0.0

        self.last_grounding_contract = self.assess_grounding(
            reranked[:limit],
            primary_lane=route.primary_lane,
        )
        return reranked[:limit]

    def build_context(
        self,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
    ) -> str:
        hits = self.search(query, top_k=top_k, profile_id=profile_id)
        if not hits:
            return ""

        blocks = []
        for hit in hits:
            header = (
                f"[SOURCE] {hit.source}:{hit.path} | lane={hit.lane} "
                f"| zone={hit.zone} | score={hit.score}"
            )
            blocks.append(f"{header}\n{hit.text}")
        return "\n\n".join(blocks)

    def status(self) -> dict:
        local_status = self.local_library.status()
        external_status = self.external_library.status()
        zones = {
            **{f"local.{zone}": count for zone, count in local_status["zones"].items()},
            **{f"external_brain.{zone}": count for zone, count in external_status["zones"].items()},
        }
        lanes = {
            **{f"local.{lane}": count for lane, count in local_status.get("lanes", {}).items()},
            **{
                f"external_brain.{lane}": count
                for lane, count in external_status.get("lanes", {}).items()
            },
        }
        return {
            "root": str(self.local_library.root),
            "documents": local_status["documents"] + external_status["documents"],
            "zones": zones,
            "lanes": lanes,
            "roots": {
                "local": local_status["root"],
                "external_brain": external_status["root"],
            },
            "sources": {
                "local": local_status,
                "external_brain": external_status,
            },
        }

    def assess_grounding(
        self,
        hits: list[LibraryDocument],
        *,
        primary_lane: str | None = None,
        self_query_claim: str | None = None,
        graph_inference: bool = False,
    ) -> dict:
        grounding = self.grounding_judge.assess(
            hits,
            primary_lane=primary_lane,
            self_query_claim=self_query_claim,
            conflict_score=self.knowledge_conflict_score,
            graph_inference=graph_inference,
        )
        self.last_grounding_contract = grounding.to_dict()
        return self.last_grounding_contract

    def _dedupe_hits(self, hits: list[LibraryDocument]) -> list[LibraryDocument]:
        unique: dict[tuple[str, str], LibraryDocument] = {}
        for hit in hits:
            key = (hit.source, hit.path)
            current = unique.get(key)
            if current is None or hit.score > current.score:
                unique[key] = hit
        return list(unique.values())

    def _rerank_hits(self, hits: list[LibraryDocument], route: KnowledgeRoute) -> list[LibraryDocument]:
        lane_rank = {lane: index for index, lane in enumerate(route.lane_order)}
        reranked: list[LibraryDocument] = []
        for hit in hits:
            adjusted = hit.score
            if hit.source == "local":
                adjusted *= 1.35 if route.local_priority else 1.05
            elif hit.lane in lane_rank:
                adjusted *= max(1.18 - (lane_rank[hit.lane] * 0.08), 0.92)
            else:
                adjusted *= 0.92

            adjusted += self._graph_relationship_bonus(hit, route)

            if route.primary_lane == "self" and hit.lane == "self":
                adjusted += 0.35
                if route.budget.allows("graph_awareness") and hit.zone.startswith("graph_system"):
                    adjusted += 0.25
            elif route.primary_lane == "procedural" and hit.lane == "procedural":
                adjusted += 0.35
            elif route.primary_lane == "user" and hit.lane == "user":
                adjusted += 0.3
            elif route.primary_lane == "world" and hit.lane == "world":
                adjusted += 0.15

            if hit.source == "local" and route.primary_lane in {"self", "procedural", "user"}:
                adjusted += 0.4

            reranked.append(
                LibraryDocument(
                    path=hit.path,
                    zone=hit.zone,
                    source=hit.source,
                    score=round(adjusted, 3),
                    text=hit.text,
                    metadata=dict(hit.metadata),
                    lane=hit.lane,
                    canonical_zone=hit.canonical_zone,
                )
            )

        reranked.sort(key=lambda item: item.score, reverse=True)
        return reranked

    def _graph_relationship_bonus(self, hit: LibraryDocument, route: KnowledgeRoute) -> float:
        if hit.source != "external_brain" or route.primary_lane != "self":
            return 0.0
        if not route.budget.allows("graph_awareness"):
            return 0.0
        query = str(route.query or "").lower()
        graph_markers = (
            "what calls",
            "calls",
            "reads",
            "writes",
            "relationship",
            "relationships",
            "data flow",
            "control flow",
            "runtime data",
            "ollama",
        )
        if not any(marker in query for marker in graph_markers):
            return 0.0
        if hit.zone == "graph_system.relationships" or hit.canonical_zone == "self.system_map.relationships":
            return 1.25
        if hit.zone.startswith("graph_system.") or hit.canonical_zone.startswith("self.system_map."):
            return 0.45
        return 0.0
