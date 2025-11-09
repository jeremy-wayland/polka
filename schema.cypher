// ============================================================================
// Neo4j Cypher Script: Initialize Chat History Schema
// ============================================================================
// Run this script in Neo4j Browser or cypher-shell to set up the database
// for storing Ollama chat conversations
//
// Usage in cypher-shell:
// cypher-shell -u neo4j -p password < schema.cypher
// ============================================================================
CREATE CONSTRAINT session_id_unique IF NOT EXISTS
FOR (s:Session)
REQUIRE s.id IS UNIQUE;

CREATE CONSTRAINT message_id_unique IF NOT EXISTS
FOR (m:Message)
REQUIRE m.id IS UNIQUE;

CREATE INDEX session_created IF NOT EXISTS
FOR (s:Session)
ON (s.created_at);

CREATE INDEX session_updated IF NOT EXISTS
FOR (s:Session)
ON (s.updated_at);

CREATE INDEX message_timestamp IF NOT EXISTS
FOR (m:Message)
ON (m.timestamp);

CREATE INDEX message_role IF NOT EXISTS
FOR (m:Message)
ON (m.role);

CREATE INDEX message_model IF NOT EXISTS
FOR (m:Message)
ON (m.model);

// Topics: unique by name for classification
CREATE CONSTRAINT topic_name_unique IF NOT EXISTS
FOR (t:Topic)
REQUIRE t.name IS UNIQUE;

// Topics linkage:
// The application creates `(:Session)-[:HAS_TOPIC]->(:Topic)` edges at session end.
// No explicit schema is required for relationships in Neo4j.

// Optional relationship properties index (Neo4j 5+ supports b-tree on rel props via indexes on projections; omitted for simplicity)

// Summaries: one per session by default (id == session_id)
CREATE CONSTRAINT summary_id_unique IF NOT EXISTS
FOR (s:Summary)
REQUIRE s.id IS UNIQUE;

CREATE INDEX summary_created IF NOT EXISTS
FOR (s:Summary)
ON (s.created_at);

// Vector indexes for embeddings
CREATE VECTOR INDEX summary_embedding IF NOT EXISTS
FOR (s:Summary)
ON (s.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 1024,
    `vector.similarity_function`: 'cosine'
  }
};

CREATE VECTOR INDEX topic_embedding IF NOT EXISTS
FOR (t:Topic)
ON (t.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 1024,
    `vector.similarity_function`: 'cosine'
  }
};