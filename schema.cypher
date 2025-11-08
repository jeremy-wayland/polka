-- ============================================================================
-- Neo4j Cypher Script: Initialize Chat History Schema
-- ============================================================================
-- Run this script in Neo4j Browser or cypher-shell to set up the database
-- for storing Ollama chat conversations
--
-- Usage in cypher-shell:
-- cypher-shell -u neo4j -p password < neo4j_schema.cypher
-- ============================================================================

-- Create unique constraints for data integrity and query performance
CREATE CONSTRAINT session_id_unique IF NOT EXISTS 
  FOR (s:Session) REQUIRE s.id IS UNIQUE;

CREATE CONSTRAINT message_id_unique IF NOT EXISTS 
  FOR (m:Message) REQUIRE m.id IS UNIQUE;

-- Create indices for faster queries
CREATE INDEX session_created IF NOT EXISTS 
  FOR (s:Session) ON (s.created_at);

CREATE INDEX session_updated IF NOT EXISTS 
  FOR (s:Session) ON (s.updated_at);

CREATE INDEX message_timestamp IF NOT EXISTS 
  FOR (m:Message) ON (m.timestamp);

CREATE INDEX message_role IF NOT EXISTS 
  FOR (m:Message) ON (m.role);

CREATE INDEX message_model IF NOT EXISTS 
  FOR (m:Message) ON (m.model);

-- ============================================================================
-- Optional: Entity Extraction Schema (for future knowledge graph features)
-- ============================================================================
-- Uncomment these if you want to extract entities from conversations

-- CREATE CONSTRAINT entity_name_unique IF NOT EXISTS 
--   FOR (e:Entity) REQUIRE e.name IS UNIQUE;
-- 
-- CREATE INDEX entity_type IF NOT EXISTS 
--   FOR (e:Entity) ON (e.type);
-- 
-- CREATE INDEX mention_confidence IF NOT EXISTS 
--   FOR (m:Mention) ON (m.confidence);

-- ============================================================================
-- Useful Queries for Managing Chat History
-- ============================================================================

-- View all sessions
-- MATCH (s:Session) 
-- RETURN s.id, s.message_count, s.created_at, s.updated_at 
-- ORDER BY s.created_at DESC;

-- View messages in a specific session
-- MATCH (s:Session {id: "session_20250108_120000_abc12345"})-[:HAS_MESSAGE]->(m:Message)
-- RETURN m.role, m.content, m.timestamp 
-- ORDER BY m.timestamp ASC;

-- Search conversations for specific keywords
-- MATCH (m:Message) 
-- WHERE m.content CONTAINS "machine learning"
-- MATCH (s:Session)-[:HAS_MESSAGE]->(m)
-- RETURN s.id, m.role, m.content, m.timestamp 
-- ORDER BY m.timestamp DESC;

-- Get session statistics
-- MATCH (s:Session {id: "session_20250108_120000_abc12345"})-[:HAS_MESSAGE]->(m:Message)
-- WITH s, count(m) as total_messages, 
--      sum(CASE WHEN m.role = 'user' THEN 1 ELSE 0 END) as user_msgs,
--      sum(CASE WHEN m.role = 'assistant' THEN 1 ELSE 0 END) as assistant_msgs
-- RETURN s.id, s.created_at, s.updated_at, total_messages, user_msgs, assistant_msgs;

-- Delete old sessions (older than 30 days)
-- MATCH (s:Session) 
-- WHERE s.created_at < datetime() - duration('P30D')
-- DETACH DELETE s;
