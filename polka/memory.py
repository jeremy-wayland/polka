"""Core Neo4j-backed chat memory primitives.

This module now provides only the `ChatMemory` class for storing and
retrieving chat sessions and messages in Neo4j. All interactive CLI logic
has been migrated to `src/cli/ai_terminal.py` which is the sole supported
entrypoint (exposed as the `polka` console script).

Responsibilities:
    - Establish / reuse a session node
    - Persist messages with roles and timestamps
    - Provide simple history and session listing helpers

Not in scope anymore:
    - Command parsing (/exit, /history, etc.)
    - Interactive loops
    - Export / summary UX

Callers (e.g. the AI terminal) are responsible for higher-level workflow.
"""

import os
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

from neo4j import GraphDatabase


class ChatMemory:
    """
    Manages chat history storage and retrieval from Neo4j.

    This class handles the persistence of chat sessions and messages
    in a Neo4j graph database, allowing for session resumption and
    conversation history management.
    """

    def __init__(
        self,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password",
        session_id: Optional[str] = None,
    ) -> None:
        """
        Initialize Neo4j connection and session.

        Args:
            neo4j_uri: URI for Neo4j database connection
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
            session_id: Optional existing session ID to resume
        """
        # Load from environment variables if not provided
        uri = os.environ.get("NEO4J_URI", neo4j_uri)
        user = os.environ.get("NEO4J_USER", neo4j_user)
        password = os.environ.get("NEO4J_PASSWORD", neo4j_password)

        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.session_id = session_id or self._generate_session_id()
        self._init_graph()

    def _generate_session_id(self) -> str:
        """
        Generate a unique session ID.

        Returns:
            A string representing the new session ID
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_suffix = str(uuid4())[:8]
        return f"session_{timestamp}_{random_suffix}"

    def _init_graph(self) -> None:
        """
        Initialize the graph schema for storing conversations.

        Creates or updates the session node with initial metadata.
        """
        with self.driver.session() as session:
            session.run(
                """
                MERGE (s:Session {id: $session_id})
                ON CREATE SET 
                    s.created_at = datetime(),
                    s.updated_at = datetime(),
                    s.message_count = 0
                ON MATCH SET s.updated_at = datetime()
            """,
                session_id=self.session_id,
            )

    def add_message(self, role: str, content: str, model: Optional[str] = None) -> None:
        """
        Save a message to Neo4j.

        Args:
            role: The role of the message sender (e.g., 'user', 'assistant')
            content: The message content
            model: Optional model name used for the response
        """
        message_id = str(uuid4())
        with self.driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                CREATE (m:Message {
                    id: $message_id,
                    role: $role,
                    content: $content,
                    timestamp: datetime(),
                    model: $model
                })
                CREATE (s)-[:HAS_MESSAGE]->(m)
                SET s.message_count = s.message_count + 1,
                    s.updated_at = datetime()
            """,
                session_id=self.session_id,
                message_id=message_id,
                role=role,
                content=content,
                model=model,
            )

    def get_conversation_history(self) -> List[Dict[str, str]]:
        """
        Retrieve conversation history from Neo4j.

        Returns:
            List of message dictionaries with role, content, and timestamp
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session {id: $session_id})-[:HAS_MESSAGE]->(m:Message)
                RETURN m.role as role, m.content as content, m.timestamp as timestamp
                ORDER BY m.timestamp ASC
            """,
                session_id=self.session_id,
            )

            return [
                {
                    "role": record["role"],
                    "content": record["content"],
                    "timestamp": str(record["timestamp"]),
                }
                for record in result
            ]

    def get_recent_sessions(self, limit: int = 10) -> List[Dict[str, str]]:
        """
        List recent sessions.

        Args:
            limit: Maximum number of sessions to return

        Returns:
            List of session dictionaries with id, created_at, and message_count
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session)
                RETURN s.id as id, s.created_at as created_at, s.message_count as message_count
                ORDER BY s.created_at DESC
                LIMIT $limit
            """,
                limit=limit,
            )

            return [
                {
                    "id": record["id"],
                    "created_at": str(record["created_at"]),
                    "message_count": record["message_count"],
                }
                for record in result
            ]

    def session_exists(self, session_id: str) -> bool:
        """
        Check if a session exists.

        Args:
            session_id: The session ID to check

        Returns:
            True if the session exists, False otherwise
        """
        with self.driver.session() as session:
            result = session.run(
                "MATCH (s:Session {id: $id}) RETURN s.id", id=session_id
            )
            return result.single() is not None

    def close(self) -> None:
        """Close the Neo4j driver connection."""
        self.driver.close()
