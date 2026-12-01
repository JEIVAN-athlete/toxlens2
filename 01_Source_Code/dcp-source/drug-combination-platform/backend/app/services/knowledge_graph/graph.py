"""Evidence knowledge graph.

The graph's purpose is not to display two drug names with a line between them.
Every **edge** carries the provenance of the statement it represents — source,
study type, evidence grade, dose context and limitations — so a researcher can
click a relationship and see what it rests on. An edge without provenance is
rejected at construction time, which is what stops the graph from degenerating
into decoration.

Two backends behind one interface:

``EmbeddedGraphStore`` (default)
    An in-process property graph. No server needed.

``Neo4jGraphStore``
    Used when ``NEO4J_URI`` is configured. The Cypher it writes is in
    ``CYPHER_SCHEMA`` and ``_MERGE_*`` below, so the mapping is auditable even
    when no server is available to run it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable

from app.core.evidence import EvidenceGrade, EvidenceItem, Finding
from app.core.logging import get_logger

logger = get_logger(__name__)


class NodeType(str, Enum):
    ACTIVE_INGREDIENT = "ActiveIngredient"
    CHEMICAL_STRUCTURE = "ChemicalStructure"
    THERAPEUTIC_TARGET = "TherapeuticTarget"
    BIOLOGICAL_PATHWAY = "BiologicalPathway"
    ENZYME = "Enzyme"
    TRANSPORTER = "Transporter"
    MECHANISM = "Mechanism"
    INTERACTION = "Interaction"
    ADVERSE_EFFECT = "AdverseEffect"
    TOXICITY_ENDPOINT = "ToxicityEndpoint"
    FORMULATION = "Formulation"
    COMPATIBILITY_FINDING = "CompatibilityFinding"
    STUDY = "Study"
    EVIDENCE_SOURCE = "EvidenceSource"
    DOSE_CONTEXT = "DoseContext"


class EdgeType(str, Enum):
    ACTS_ON = "ACTS_ON"
    PARTICIPATES_IN = "PARTICIPATES_IN"
    INHIBITS = "INHIBITS"
    INDUCES = "INDUCES"
    IS_METABOLISED_BY = "IS_METABOLISED_BY"
    IS_TRANSPORTED_BY = "IS_TRANSPORTED_BY"
    MAY_ALTER_EXPOSURE_OF = "MAY_ALTER_EXPOSURE_OF"
    HAS_REPORTED_COMBINATION_EFFECT = "HAS_REPORTED_COMBINATION_EFFECT"
    ASSOCIATED_WITH = "ASSOCIATED_WITH"
    PREDICTED_FOR_ENDPOINT = "PREDICTED_FOR_ENDPOINT"
    HAS_STRUCTURE = "HAS_STRUCTURE"
    HAS_COMPATIBILITY_FINDING = "HAS_COMPATIBILITY_FINDING"
    REPORTS = "REPORTS"
    SUPPORTED_BY = "SUPPORTED_BY"
    APPLIES_AT = "APPLIES_AT"


@dataclass
class Node:
    id: str
    type: NodeType
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    """A relationship. Provenance is mandatory, not optional."""

    id: str
    source: str
    target: str
    type: EdgeType
    label: str
    grade: EvidenceGrade
    evidence_ids: list[str]
    properties: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.evidence_ids and self.grade is not EvidenceGrade.NO_EVIDENCE:
            raise ValueError(
                f"Edge {self.id} ({self.type}) has no supporting evidence. Every graph "
                f"relationship must carry provenance; unprovenanced edges are rejected."
            )


class GraphBuildError(RuntimeError):
    pass


class EmbeddedGraphStore:
    """In-process property graph with provenance-preserving edges."""

    backend = "embedded"

    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}

    def add_node(self, node: Node) -> Node:
        existing = self.nodes.get(node.id)
        if existing:
            existing.properties.update(node.properties)
            return existing
        self.nodes[node.id] = node
        return node

    def add_edge(self, edge: Edge) -> Edge:
        if edge.source not in self.nodes or edge.target not in self.nodes:
            raise GraphBuildError(
                f"Edge {edge.id} references a missing node "
                f"({edge.source} -> {edge.target})."
            )
        existing = self.edges.get(edge.id)
        if existing:
            merged = sorted(set(existing.evidence_ids) | set(edge.evidence_ids))
            existing.evidence_ids = merged
            # Keep the strongest grade seen for an edge asserted more than once.
            if edge.grade.rank < existing.grade.rank:
                existing.grade = edge.grade
            existing.properties.update(edge.properties)
            return existing
        self.edges[edge.id] = edge
        return edge

    def neighbours(self, node_id: str) -> list[tuple[Edge, Node]]:
        out = []
        for edge in self.edges.values():
            if edge.source == node_id:
                out.append((edge, self.nodes[edge.target]))
            elif edge.target == node_id:
                out.append((edge, self.nodes[edge.source]))
        return out

    def to_dict(self) -> dict:
        return {
            "backend": self.backend,
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type.value,
                    "label": n.label,
                    "properties": n.properties,
                }
                for n in self.nodes.values()
            ],
            "edges": [
                {
                    "id": e.id,
                    "source": e.source,
                    "target": e.target,
                    "type": e.type.value,
                    "label": e.label,
                    "grade": e.grade.value,
                    "grade_display": e.grade.display,
                    "is_experimental": e.grade.is_experimental,
                    "evidence_ids": e.evidence_ids,
                    "properties": e.properties,
                }
                for e in self.edges.values()
            ],
            "statistics": self.statistics(),
        }

    def statistics(self) -> dict:
        by_node_type: dict[str, int] = {}
        for n in self.nodes.values():
            by_node_type[n.type.value] = by_node_type.get(n.type.value, 0) + 1
        by_edge_type: dict[str, int] = {}
        by_grade: dict[str, int] = {}
        for e in self.edges.values():
            by_edge_type[e.type.value] = by_edge_type.get(e.type.value, 0) + 1
            by_grade[e.grade.value] = by_grade.get(e.grade.value, 0) + 1
        return {
            "n_nodes": len(self.nodes),
            "n_edges": len(self.edges),
            "nodes_by_type": by_node_type,
            "edges_by_type": by_edge_type,
            "edges_by_evidence_grade": by_grade,
            "n_experimentally_supported_edges": sum(
                1 for e in self.edges.values() if e.grade.is_experimental
            ),
        }


#: Constraints applied when a Neo4j backend is configured.
CYPHER_SCHEMA: tuple[str, ...] = (
    "CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:GraphNode) REQUIRE n.id IS UNIQUE",
    "CREATE INDEX node_type IF NOT EXISTS FOR (n:GraphNode) ON (n.type)",
    "CREATE INDEX edge_grade IF NOT EXISTS FOR ()-[r:RELATION]-() ON (r.grade)",
)

_MERGE_NODE = """
MERGE (n:GraphNode {id: $id})
SET n.type = $type, n.label = $label, n.analysis_id = $analysis_id, n += $properties
"""

_MERGE_EDGE = """
MATCH (a:GraphNode {id: $source}), (b:GraphNode {id: $target})
MERGE (a)-[r:RELATION {id: $id}]->(b)
SET r.type = $type, r.label = $label, r.grade = $grade,
    r.evidence_ids = $evidence_ids, r.analysis_id = $analysis_id, r += $properties
"""


class Neo4jGraphStore(EmbeddedGraphStore):
    """Mirrors the embedded graph into Neo4j when one is configured."""

    backend = "neo4j"

    def __init__(self, uri: str, user: str | None, password: str | None, database: str) -> None:
        super().__init__()
        self.database = database
        self._driver = None
        self.error: str | None = None
        try:
            from neo4j import GraphDatabase

            self._driver = GraphDatabase.driver(
                uri, auth=(user, password) if user else None
            )
            self._driver.verify_connectivity()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.backend = "embedded_fallback"
            logger.warning("Neo4j unavailable (%s); using embedded graph store.", self.error)

    def persist(self, analysis_id: str) -> bool:
        """Write the graph to Neo4j. Returns False if the backend is unavailable."""
        if self._driver is None or self.backend == "embedded_fallback":
            return False
        try:
            with self._driver.session(database=self.database) as session:
                for statement in CYPHER_SCHEMA:
                    try:
                        session.run(statement)
                    except Exception as exc:  # constraint may already exist
                        logger.debug("Schema statement skipped: %s", exc)
                for node in self.nodes.values():
                    session.run(
                        _MERGE_NODE,
                        id=node.id,
                        type=node.type.value,
                        label=node.label,
                        analysis_id=analysis_id,
                        properties={
                            k: v
                            for k, v in node.properties.items()
                            if isinstance(v, (str, int, float, bool))
                        },
                    )
                for edge in self.edges.values():
                    session.run(
                        _MERGE_EDGE,
                        id=edge.id,
                        source=edge.source,
                        target=edge.target,
                        type=edge.type.value,
                        label=edge.label,
                        grade=edge.grade.value,
                        evidence_ids=edge.evidence_ids,
                        analysis_id=analysis_id,
                        properties={
                            k: v
                            for k, v in edge.properties.items()
                            if isinstance(v, (str, int, float, bool))
                        },
                    )
            return True
        except Exception as exc:
            self.error = f"persist failed: {type(exc).__name__}: {exc}"
            logger.warning("Neo4j persist failed: %s", self.error)
            return False

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()


__all__ = [
    "CYPHER_SCHEMA",
    "Edge",
    "EdgeType",
    "EmbeddedGraphStore",
    "GraphBuildError",
    "Neo4jGraphStore",
    "Node",
    "NodeType",
]
