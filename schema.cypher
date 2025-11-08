// ============================================================================
// Neo4j Cypher Script: Initialize Chat History Schema
// ============================================================================
// Run this script in Neo4j Browser or cypher-shell to set up the database
// for storing Ollama chat conversations
//
// Usage in cypher-shell:
// cypher-shell -u neo4j -p password < neo4j_schema.cypher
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