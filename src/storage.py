#!/usr/bin/env python3
"""
Optional: Sync Ollama Chat History from Neo4j to Obsidian

Purpose
--------
Provides post-session enrichment: summarization, topic classification, summary/topic upsert into Neo4j with embeddings, and optional Obsidian archival. It does NOT influence live chat behavior; behavioral guidance lives in `AGENTS.md`.

Knowledge Graph Context
-----------------------
Sessions are distilled into a Neo4j knowledge base (see README "Knowledge Base & Neo4j Graph" and `schema.cypher`). This module:
1. Fetches session + messages.
2. Generates concise summary + topics (LLM with fallback heuristics).
3. Generates embeddings for summaries and topics using mxbai-embed-large:latest.
4. Upserts `Summary` and `Topic` nodes / relationships with embeddings.
5. Optionally creates Obsidian markdown files for long-term archive.

Safety & Privacy
----------------
- Does not store secrets or credentials in the graph.
- Minimizes PII; summaries should remain neutral and source-attributable.
- Fallback heuristics avoid leaking excessive raw content.

Configuration
-------------
Environment variables:
    OBSIDIAN_VAULT_PATH     (optional; if missing, Obsidian sync skipped)
    TOPIC_MODEL             (optional model name for LLM classification)
    EMBED_SUMMARY_LIMIT     (optional; max chars for summary embeddings, default 4096)
    EMBED_TOPIC_LIMIT       (optional; max chars for topic embeddings, default 128)

Usage
-----
        python storage.py                             # Sync all sessions
        python storage.py <session_id>                # Sync one session

Developer Notes
---------------
- Keep logic deterministic where possible; LLM output is validated but not truncated for storage.
- Embedding input is capped to avoid model limits; full text stored in Neo4j and Obsidian.
- Avoid expanding prompt length in `AGENTS.md`; this file only references KB behavior.
- Extend schema cautiously; prefer existing labels & relationships.
"""

import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import ollama
from neo4j import GraphDatabase


class ObsidianSync:
    """
    Sync Neo4j chat sessions to Obsidian.

    Handles the synchronization of chat session data from Neo4j to Obsidian,
    including summarization and topic classification with embeddings.
    """

    def __init__(
        self,
        obsidian_vault_path: Optional[str] = None,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password",
        topic_model: Optional[str] = None,
        embedding_model: str = "mxbai-embed-large:latest",
    ) -> None:
        """
        Initialize Obsidian and Neo4j connections.

        Args:
            obsidian_vault_path: Path to Obsidian vault
            neo4j_uri: Neo4j connection URI
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
            topic_model: Model name for topic classification
            embedding_model: Model name for embeddings

        Raises:
            ValueError: If Obsidian vault path is not provided
        """
        self.obsidian_vault_path = obsidian_vault_path or os.environ.get(
            "OBSIDIAN_VAULT_PATH"
        )

        neo4j_uri = os.environ.get("NEO4J_URI", neo4j_uri)
        neo4j_password = os.environ.get("NEO4J_PASSWORD", neo4j_password)
        neo4j_user = os.environ.get("NEO4J_USER", neo4j_user)

        if not self.obsidian_vault_path:
            raise ValueError(
                "Must provide OBSIDIAN_VAULT_PATH "
                "via environment variables or parameters"
            )

        assert self.obsidian_vault_path is not None  # for type checker

        self.neo4j_driver = GraphDatabase.driver(
            neo4j_uri, auth=(neo4j_user, neo4j_password)
        )

        # model for summarization and topic classification
        self.topic_model = (
            topic_model or os.environ.get("TOPIC_MODEL") or "qwen2.5:7b"
        )

        self.embedding_model = embedding_model

        # embedding input limits to avoid model overhead
        self.embed_summary_limit = int(
            os.environ.get("EMBED_SUMMARY_LIMIT", 4096)
        )
        self.embed_topic_limit = int(os.environ.get("EMBED_TOPIC_LIMIT", 128))

    def _truncate_for_embedding(self, text: str, limit: int) -> str:
        """
        Safely truncate text for embedding generation.

        Args:
            text: Text to truncate
            limit: Maximum character limit

        Returns:
            Truncated text
        """
        if len(text) <= limit:
            return text
        # Find last space before limit to avoid cutting mid-word
        truncated = text[:limit]
        last_space = truncated.rfind(" ")
        if last_space > limit * 0.8:  # Only use space if it's not too far back
            truncated = truncated[:last_space]
        return truncated + "…"

    def generate_embedding(
        self, text: str, limit: Optional[int] = None
    ) -> Optional[List[float]]:
        """
        Generate embedding for text using the embedding model.

        Args:
            text: Text to embed
            limit: Optional character limit (defaults to summary limit)

        Returns:
            List of floats representing the embedding, or None if failed
        """
        try:
            # Apply embedding-specific truncation
            if limit is None:
                limit = self.embed_summary_limit
            embedding_text = self._truncate_for_embedding(text, limit)

            response = ollama.embeddings(
                model=self.embedding_model, prompt=embedding_text
            )
            return response.get("embedding")
        except Exception:
            return None

    def get_session_data(self, session_id: str) -> Optional[Dict]:
        """
        Retrieve session data from Neo4j.

        Args:
            session_id: The session ID to retrieve

        Returns:
            Dictionary containing session data or None if not found
        """
        with self.neo4j_driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session {id: $session_id})-[:HAS_MESSAGE]->(m:Message)
                RETURN 
                    s.id as session_id,
                    s.created_at as created_at,
                    s.message_count as message_count,
                    collect({role: m.role, content: m.content}) as messages,
                    collect(DISTINCT m.model) as models
                LIMIT 1
            """,
                session_id=session_id,
            )

            record = result.single()
            if not record:
                return None

            return {
                "session_id": record["session_id"],
                "created_at": str(record["created_at"]),
                "message_count": record["message_count"],
                "messages": record["messages"],
                "model": record["models"][0] if record["models"] else "unknown",
            }

    def get_all_sessions(self) -> List[Dict]:
        """
        Get all sessions from Neo4j.

        Returns:
            List of session dictionaries
        """
        with self.neo4j_driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session)
                RETURN s.id as session_id, s.created_at as created_at, s.message_count as message_count
                ORDER BY s.created_at DESC
            """
            )

            return [
                {
                    "session_id": record["session_id"],
                    "created_at": str(record["created_at"]),
                    "message_count": record["message_count"],
                }
                for record in result
            ]

    def generate_summary(
        self, messages: List[Dict], max_length: int = 500
    ) -> str:
        """
        Summarize the conversation via LLM with bullet summary + abstract.

        Falls back to heuristic summary when Ollama is unavailable.
        Note: max_length parameter is kept for backward compatibility but ignored.

        Args:
            messages: List of message dictionaries
            max_length: Deprecated - no longer used for truncation

        Returns:
            Generated summary string (full length)
        """
        try:
            system = (
                "You are a helpful assistant that writes concise session summaries. "
                "Return a JSON object with keys: 'abstract' (1-2 sentences), "
                "'bullets' (array of 3-6 short bullets)."
            )
            prompt = (
                "Summarize this chat session. Keep it specific, not generic. "
                "Focus on goals, decisions, and outcomes."
            )
            content = "\n\n".join(
                [f"{m['role'].upper()}: {m['content']}" for m in messages][-50:]
            )
            response = ollama.chat(
                model=self.topic_model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt + "\n\n" + content},
                ],
                options={"format": "json"},
                stream=False,
            )
            txt = response.message.content or ""
            data = None
            try:
                data = json.loads(txt)
            except Exception:
                # if the model didn't return JSON, wrap it as abstract
                data = {
                    "abstract": txt or "Failed to parse summary",
                    "bullets": [],
                }
            abstract = (data.get("abstract") or "").strip()
            bullets = data.get("bullets") or []
            summary_str = abstract + (
                "\n- " + "\n- ".join(bullets) if bullets else ""
            )
            return summary_str
        except Exception:
            # heuristic fallback - no truncation
            user_messages = [m for m in messages if m.get("role") == "user"]
            if not user_messages:
                return "No user messages in this session"
            first_msg = user_messages[0]["content"]
            last_msg = user_messages[-1]["content"]
            turns = len(user_messages)
            summary = f"Session with {turns} user turns.\n\nFirst message: {first_msg}\n\nLast message: {last_msg}"
            return summary

    def classify_topics(self, messages: List[Dict]) -> List[Tuple[str, float]]:
        """
        Classify session topics via LLM, returning [(topic, confidence)].

        Falls back to simple keyword extraction when Ollama is unavailable.

        Args:
            messages: List of message dictionaries

        Returns:
            List of (topic, confidence) tuples
        """
        try:
            system = (
                "You extract specific topics from a chat session. Return JSON with "
                "key 'topics' as an array of objects {name, confidence}. Use concrete, reusable nouns."
            )
            prompt = "Identify 3-7 concise topics for this session. Prefer reusable terms (e.g., 'Neo4j', 'Ollama', 'Prompt Engineering')."
            content = "\n\n".join(
                [f"{m['role'].upper()}: {m['content']}" for m in messages][
                    -100:
                ]
            )
            response = ollama.chat(
                model=self.topic_model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt + "\n\n" + content},
                ],
                options={"format": "json"},
                stream=False,
            )
            raw = response.message.content or "{}"
            data = json.loads(raw)
            topics = data.get("topics") or []
            out: List[Tuple[str, float]] = []
            for t in topics:
                name = (t.get("name") or "").strip()
                conf = float(t.get("confidence") or 0.7)
                if name:
                    out.append((name[:80], max(0.0, min(conf, 1.0))))
            # de-dup
            seen = set()
            deduped = []
            for name, conf in out:
                key = name.lower()
                if key not in seen:
                    seen.add(key)
                    deduped.append((name, conf))
            return deduped[:10]
        except Exception:
            # keyword fallback
            import re

            text = " ".join(m.get("content", "") for m in messages)[-5000:]
            words = re.findall(r"[A-Za-z][A-Za-z0-9_+-]{2,}", text)
            stop = set(
                "the a an and or but you your for with this that have has are was were to of in on it as by from be is am we i they them us our not will would can could should about into over under after before code chat model neo4j message session assistant user system prompt".split()
            )
            freq: Dict[str, int] = {}
            for w in words:
                k = w.strip().strip("-_").lower()
                if k in stop or len(k) < 3:
                    continue
                freq[k] = freq.get(k, 0) + 1
            top = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:6]
            return [(w.title(), min(1.0, 0.5 + c / 20.0)) for w, c in top]

    def upsert_topics_for_session(
        self, session_id: str, topics: List[Tuple[str, float]]
    ) -> None:
        """
        Upsert Topic nodes and HAS_TOPIC relations with confidence property and embeddings.

        Args:
            session_id: The session ID
            topics: List of (topic_name, confidence) tuples
        """
        if not topics:
            return
        with self.neo4j_driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                WITH s
                UNWIND $topics AS t
                MERGE (topic:Topic {name: t.name})
                MERGE (s)-[r:HAS_TOPIC]->(topic)
                SET r.confidence = t.confidence,
                    topic.updated_at = datetime(),
                    topic.created_at = coalesce(topic.created_at, datetime()),
                    topic.embedding = t.embedding
                """,
                session_id=session_id,
                topics=[
                    {
                        "name": n,
                        "confidence": c,
                        "embedding": self.generate_embedding(
                            n, self.embed_topic_limit
                        )
                        or [],
                    }
                    for n, c in topics
                ],
            )

    def create_obsidian_file(
        self,
        session_data: Dict,
        topics: Optional[List[Tuple[str, float]]] = None,
        summary_text: Optional[str] = None,
    ) -> bool:
        """
        Create an Obsidian markdown file for a session.

        Args:
            session_data: Session data dictionary
            topics: Optional list of topics
            summary_text: Optional summary text

        Returns:
            True if successful, False otherwise
        """
        try:
            # Generate summary and topics
            summary = (
                summary_text
                if summary_text is not None
                else self.generate_summary(session_data["messages"])
            )
            topics = (
                topics
                if topics is not None
                else self.classify_topics(session_data["messages"])
            )
            topic_names = [t[0] for t in topics]

            # Create markdown content
            frontmatter = f"""---
session_id: {session_data["session_id"]}
created_at: {session_data["created_at"]}
message_count: {session_data["message_count"]}
model: {session_data["model"]}
topics: {", ".join(topic_names)}
---

# Session Summary

{summary}

## Topics
{chr(10).join(f"- {name}" for name, _ in topics)}
"""

            # Write to file - obsidian_vault_path is guaranteed to exist from __init__
            assert self.obsidian_vault_path is not None
            file_path = os.path.join(
                self.obsidian_vault_path, f"{session_data['session_id']}.md"
            )
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(frontmatter)

            print(f"✅ Synced session {session_data['session_id']} to Obsidian")
            return True

        except Exception as e:
            print(f"❌ Error creating Obsidian file: {e}")
            return False

    def upsert_summary_for_session(
        self,
        session_id: str,
        summary_text: str,
        topics: List[Tuple[str, float]],
    ) -> None:
        """
        Create/merge a Summary node with embedding, link to Session and Topics.

        Args:
            session_id: The session ID
            summary_text: The summary text
            topics: List of topics
        """
        summary_embedding = self.generate_embedding(summary_text) or []
        with self.neo4j_driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                MERGE (sum:Summary {id: $session_id})
                SET sum.text = $text,
                    sum.embedding = $embedding,
                    sum.updated_at = datetime(),
                    sum.created_at = coalesce(sum.created_at, datetime())
                MERGE (s)-[:HAS_SUMMARY]->(sum)
                WITH sum
                UNWIND $topics AS t
                MERGE (topic:Topic {name: t.name})
                MERGE (sum)-[:REFERENCES_TOPIC]->(topic)
                """,
                session_id=session_id,
                text=summary_text,
                embedding=summary_embedding,
                topics=[{"name": n} for n, _ in topics],
            )

    def sync_session(self, session_id: str) -> bool:
        """
        Sync a specific session to Obsidian.

        Args:
            session_id: The session ID to sync

        Returns:
            True if successful, False otherwise
        """
        session_data = self.get_session_data(session_id)
        if not session_data:
            print(f"❌ Session {session_id} not found in Neo4j")
            return False

        # summarize and classify, upsert into graph, then send to obsidian
        summary = self.generate_summary(session_data["messages"])
        topics = self.classify_topics(session_data["messages"])
        try:
            self.upsert_topics_for_session(session_id, topics)
            self.upsert_summary_for_session(session_id, summary, topics)
        except Exception as e:
            print(f"⚠️ Topic upsert failed: {e}")
        return self.create_obsidian_file(session_data, topics, summary)

    def sync_all_new_sessions(self) -> int:
        """
        Sync all new sessions to Notion.

        Returns:
            Number of sessions successfully synced
        """
        sessions = self.get_all_sessions()
        synced_count = 0

        print(f"Found {len(sessions)} sessions in Neo4j")
        print("Syncing to Obsidian...\n")

        for session in sessions:
            if self.sync_session(session["session_id"]):
                synced_count += 1

        print(
            f"\n✅ Successfully synced {synced_count}/{len(sessions)} sessions"
        )
        return synced_count

    def close(self) -> None:
        """Close the Neo4j connection."""
        self.neo4j_driver.close()


def main() -> None:
    """
    Main entry point for the Obsidian sync utility.

    Parses command line arguments and syncs sessions to Obsidian.
    """
    try:
        syncer = ObsidianSync()

        if len(sys.argv) > 1:
            # Sync specific session
            session_id = sys.argv[1]
            syncer.sync_session(session_id)
        else:
            # Sync all sessions
            syncer.sync_all_new_sessions()

        syncer.close()

    except ValueError as e:
        print(f"❌ Configuration error: {e}")
        print("\nSetup instructions:")
        print("1. Set environment variable:")
        print("   export OBSIDIAN_VAULT_PATH='/path/to/your/obsidian/vault'")
        sys.exit(1)

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    main()
