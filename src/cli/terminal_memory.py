"""
Terminal Memory - minimal per-session memory with summary and topics.

This version keeps only single-session persistence and provides helpers to
generate a lightweight summary and classify topics at session end.
Tool/result-specific storage is intentionally removed for speed.
"""

import os
from typing import List, Optional

from ..memory import ChatMemory


class TerminalMemory(ChatMemory):
    """
    Minimal memory for terminal sessions with session type and summarization.
    """

    def __init__(
        self,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password",
        session_id: Optional[str] = None,
    ) -> None:
        """
        Initialize terminal memory with session type marking.

        Args:
            neo4j_uri: Neo4j connection URI
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
            session_id: Optional existing session ID
        """
        # Load from environment variables if not provided
        uri = os.environ.get("NEO4J_URI", neo4j_uri)
        user = os.environ.get("NEO4J_USER", neo4j_user)
        password = os.environ.get("NEO4J_PASSWORD", neo4j_password)

        super().__init__(uri, user, password, session_id)
        self._mark_as_terminal_session()

    def _mark_as_terminal_session(self) -> None:
        """
        Mark this session as a terminal session in the database.
        """
        with self.driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                SET s.session_type = 'terminal',
                    s.tool_count = 0,
                    s.command_count = 0
            """,
                session_id=self.session_id,
            )

    # Tool/result storage methods intentionally removed

    def summarize_session(
        self, summary_model: str = "qwen2:0.5b"
    ) -> Optional[str]:
        """
        Generate and store a session summary using a lightweight model.

        Args:
            summary_model: Model to use for summarization

        Returns:
            The generated summary text or None if no summary could be generated
        """
        try:
            import ollama
            import json

            # Get session messages for summarization
            history = self.get_conversation_history()
            if not history:
                return None

            # Filter to get key interactions
            user_messages = [m for m in history if m["role"] == "user"]

            if not user_messages:
                return None

            # Build summary prompt
            system_prompt = (
                "You create concise terminal session summaries. "
                "Return JSON with 'abstract' (1 sentence) and 'bullets' (3-6 short items)."
            )

            content_parts = []
            content_parts.append(
                f"Terminal session with {len(user_messages)} user requests."
            )

            # Add first and last user messages
            if user_messages:
                content_parts.append(
                    f"First request: {user_messages[0]['content'][:100]}"
                )
                if len(user_messages) > 1:
                    content_parts.append(
                        f"Last request: {user_messages[-1]['content'][:100]}"
                    )

            # Add notable tool results
            # Keep terminal variant minimal – no tool tracking

            prompt_content = "\n".join(content_parts)

            try:
                response = ollama.chat(
                    model=summary_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": f"Summarize this terminal session:\n\n{prompt_content}",
                        },
                    ],
                    options={"format": "json"},
                    stream=False,
                )

                summary_data = json.loads(response.message.content or "{}")
                abstract = summary_data.get("abstract", "").strip()
                bullets = summary_data.get("bullets", [])

                summary_text = abstract
                if bullets:
                    summary_text += "\n- " + "\n- ".join(bullets[:6])

                # Store summary in Neo4j
                self._store_summary(summary_text)
                return summary_text

            except json.JSONDecodeError:
                # Fallback to raw response
                summary_text = (response.message.content or "")[:500]
                self._store_summary(summary_text)
                return summary_text

        except Exception as e:
            # Heuristic fallback
            user_messages = [
                m
                for m in self.get_conversation_history()
                if m["role"] == "user"
            ]
            if not user_messages:
                return None

            summary = (
                f"Terminal session with {len(user_messages)} interactions. "
            )
            summary += f"Started with: {user_messages[0]['content'][:80]}..."

            self._store_summary(summary)
            return summary

    def _store_summary(self, summary_text: str) -> None:
        """
        Store summary in Neo4j as a Summary node.

        Args:
            summary_text: The summary text to store
        """
        with self.driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                MERGE (sum:Summary {id: $session_id})
                SET sum.text = $text,
                    sum.session_type = 'terminal',
                    sum.updated_at = datetime(),
                    sum.created_at = coalesce(sum.created_at, datetime())
                MERGE (s)-[:HAS_SUMMARY]->(sum)
            """,
                session_id=self.session_id,
                text=summary_text,
            )

    def classify_topics(
        self, model: str = "qwen2:0.5b", max_topics: int = 6
    ) -> List[str]:
        """
        Classify high-level topics for the current session using the LLM.

        Returns:
            A list of topic strings (deduplicated, lowercase where sensible)
        """
        try:
            import ollama
            import json

            history = self.get_conversation_history()
            if not history:
                return []

            # Take only user + assistant text to reduce context
            convo = [
                {"role": m["role"], "content": m["content"][:400]}
                for m in history
                if m["role"] in ("user", "assistant")
            ]

            sys_prompt = (
                "Extract 3-6 short topics capturing this session. "
                "Return JSON array of strings. One or two words each."
            )

            resp = ollama.chat(
                model=model,
                messages=[{"role": "system", "content": sys_prompt}] + convo,
                options={"format": "json"},
                stream=False,
            )
            raw = resp.message.content or "[]"
            data = json.loads(raw)
            if isinstance(data, dict) and "topics" in data:
                topics = data.get("topics", [])
            else:
                topics = data if isinstance(data, list) else []

            # Normalize & trim
            norm = []
            for t in topics:
                if not isinstance(t, str):
                    continue
                name = t.strip()
                if not name:
                    continue
                # Keep short, dedup case-insensitively
                name = name[:40]
                if name.lower() not in {x.lower() for x in norm}:
                    norm.append(name)
                if len(norm) >= max_topics:
                    break
            return norm
        except Exception:
            return []

    def upsert_topics_for_session(self, topics: List[str]) -> None:
        """
        Upsert Topic nodes and create HAS_TOPIC edges for this session.
        """
        if not topics:
            return
        with self.driver.session() as session:
            for name in topics:
                session.run(
                    """
                    MATCH (s:Session {id: $session_id})
                    MERGE (t:Topic {name: $name})
                    MERGE (s)-[:HAS_TOPIC]->(t)
                    """,
                    session_id=self.session_id,
                    name=name,
                )
