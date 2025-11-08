#!/usr/bin/env python3
"""
Optional: Sync Ollama Chat History from Neo4j to Notion

This script synchronizes chat sessions from Neo4j to a Notion database for
long-term archival and easy searching/sharing.

Prerequisites:
1. Create a Notion Integration: https://www.notion.so/my-integrations
2. Create a Notion database with these fields:
   - Session ID (text)
   - Created At (date)
   - Message Count (number)
   - Model (text)
   - Chat Summary (rich text)
   - Tags (multi-select)

3. Set environment variables:
   export NOTION_TOKEN="your_integration_token"
   export NOTION_DATABASE_ID="your_database_id"

Usage:
    python notion_sync.py                    # Sync all new sessions
    python notion_sync.py session_20250108_120000_abc12345  # Sync specific session
"""

import os
import sys
from datetime import datetime
from typing import Optional, Dict, List
from neo4j import GraphDatabase
import requests


class NotionSync:
    """Sync Neo4j chat sessions to Notion"""
    
    def __init__(
        self,
        notion_token: Optional[str] = None,
        notion_database_id: Optional[str] = None,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password"
    ):
        """Initialize Notion and Neo4j connections"""
        
        self.notion_token = notion_token or os.environ.get('NOTION_TOKEN')
        self.notion_database_id = notion_database_id or os.environ.get('NOTION_DATABASE_ID')
        
        if not self.notion_token or not self.notion_database_id:
            raise ValueError(
                "Must provide NOTION_TOKEN and NOTION_DATABASE_ID "
                "via environment variables or parameters"
            )
        
        self.neo4j_driver = GraphDatabase.driver(
            neo4j_uri,
            auth=(neo4j_user, neo4j_password)
        )
        
        self.notion_headers = {
            "Authorization": f"Bearer {self.notion_token}",
            "Content-Type": "application/json",
            "Notion-Version": "2022-06-28"
        }
    
    def get_session_data(self, session_id: str) -> Optional[Dict]:
        """Retrieve session data from Neo4j"""
        
        with self.neo4j_driver.session() as session:
            result = session.run('''
                MATCH (s:Session {id: $session_id})-[:HAS_MESSAGE]->(m:Message)
                RETURN 
                    s.id as session_id,
                    s.created_at as created_at,
                    s.message_count as message_count,
                    collect({role: m.role, content: m.content}) as messages,
                    collect(DISTINCT m.model) as models
                LIMIT 1
            ''', session_id=session_id)
            
            record = result.single()
            if not record:
                return None
            
            return {
                "session_id": record["session_id"],
                "created_at": str(record["created_at"]),
                "message_count": record["message_count"],
                "messages": record["messages"],
                "model": record["models"][0] if record["models"] else "unknown"
            }
    
    def get_all_sessions(self) -> List[Dict]:
        """Get all sessions from Neo4j"""
        
        with self.neo4j_driver.session() as session:
            result = session.run('''
                MATCH (s:Session)
                RETURN s.id as session_id, s.created_at as created_at, s.message_count as message_count
                ORDER BY s.created_at DESC
            ''')
            
            return [
                {
                    "session_id": record["session_id"],
                    "created_at": str(record["created_at"]),
                    "message_count": record["message_count"]
                }
                for record in result
            ]
    
    def generate_summary(self, messages: List[Dict], max_length: int = 500) -> str:
        """Generate a brief summary of the conversation"""
        
        # Get first and last user messages
        user_messages = [m for m in messages if m['role'] == 'user']
        
        if not user_messages:
            return "No user messages in this session"
        
        first_msg = user_messages[0]['content'][:100]
        last_msg = user_messages[-1]['content'][:100]
        
        summary = f"Started with: {first_msg}...\n"
        if len(user_messages) > 1:
            summary += f"Ended with: {last_msg}...\n"
        summary += f"Total turns: {len([m for m in messages if m['role'] == 'user'])}"
        
        return summary[:max_length]
    
    def create_notion_page(self, session_data: Dict) -> bool:
        """Create a Notion database entry for a session"""
        
        try:
            # Generate summary
            summary = self.generate_summary(session_data['messages'])
            
            # Create Notion page
            create_url = "https://api.notion.com/v1/pages"
            
            payload = {
                "parent": {"database_id": self.notion_database_id},
                "properties": {
                    "Session ID": {
                        "title": [{"text": {"content": session_data['session_id']}}]
                    },
                    "Created At": {
                        "date": {"start": session_data['created_at']}
                    },
                    "Message Count": {
                        "number": session_data['message_count']
                    },
                    "Model": {
                        "rich_text": [{"text": {"content": session_data['model']}}]
                    },
                    "Chat Summary": {
                        "rich_text": [{"text": {"content": summary}}]
                    },
                    "Tags": {
                        "multi_select": [
                            {"name": "archived"},
                            {"name": session_data['model']}
                        ]
                    }
                }
            }
            
            response = requests.post(
                create_url,
                headers=self.notion_headers,
                json=payload
            )
            
            if response.status_code == 200:
                print(f"✅ Synced session {session_data['session_id']} to Notion")
                return True
            else:
                print(f"❌ Failed to sync: {response.status_code}")
                print(response.text)
                return False
        
        except Exception as e:
            print(f"❌ Error creating Notion page: {e}")
            return False
    
    def sync_session(self, session_id: str) -> bool:
        """Sync a specific session to Notion"""
        
        session_data = self.get_session_data(session_id)
        if not session_data:
            print(f"❌ Session {session_id} not found in Neo4j")
            return False
        
        return self.create_notion_page(session_data)
    
    def sync_all_new_sessions(self) -> int:
        """Sync all new sessions to Notion"""
        
        sessions = self.get_all_sessions()
        synced_count = 0
        
        print(f"Found {len(sessions)} sessions in Neo4j")
        print("Syncing to Notion...\n")
        
        for session in sessions:
            if self.sync_session(session['session_id']):
                synced_count += 1
        
        print(f"\n✅ Successfully synced {synced_count}/{len(sessions)} sessions")
        return synced_count
    
    def close(self):
        """Close Neo4j connection"""
        self.neo4j_driver.close()


def main():
    """Main entry point"""
    
    try:
        syncer = NotionSync()
        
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
        print("1. Create integration: https://www.notion.so/my-integrations")
        print("2. Create database with: Session ID, Created At, Message Count, Model, Chat Summary, Tags")
        print("3. Set environment variables:")
        print("   export NOTION_TOKEN='your_token'")
        print("   export NOTION_DATABASE_ID='your_db_id'")
        sys.exit(1)
    
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
