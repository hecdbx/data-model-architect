"""
Lakebase (Autoscaling PostgreSQL) connection manager for persisting data models.

Connects to a Lakebase Autoscaling project using OAuth token refresh.
Auto-creates the data_models table on first connection.
"""

import os
import json
import uuid
import logging
from datetime import datetime

import psycopg

logger = logging.getLogger(__name__)

LAKEBASE_PROJECT = os.environ.get("LAKEBASE_PROJECT", "data-model-architect")


class LakebaseClient:
    def __init__(self):
        self._host = None
        self._endpoint_name = None

    def _get_connection(self):
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient()

        if not self._host:
            endpoints = list(
                w.postgres.list_endpoints(
                    parent=f"projects/{LAKEBASE_PROJECT}/branches/production"
                )
            )
            if not endpoints:
                raise RuntimeError(
                    f"No Lakebase endpoints found for project '{LAKEBASE_PROJECT}'"
                )
            endpoint = w.postgres.get_endpoint(name=endpoints[0].name)
            self._host = endpoint.status.hosts.host
            self._endpoint_name = endpoints[0].name

        cred = w.postgres.generate_database_credential(
            endpoint=self._endpoint_name
        )
        user = w.current_user.me().user_name

        return psycopg.connect(
            host=self._host,
            dbname="databricks_postgres",
            user=user,
            password=cred.token,
            sslmode="require",
            autocommit=True,
        )

    def _ensure_table(self, conn):
        conn.execute("""
            CREATE TABLE IF NOT EXISTS data_models (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                name VARCHAR(255) NOT NULL,
                model_type VARCHAR(50) NOT NULL,
                catalog VARCHAR(255) NOT NULL,
                schema_name VARCHAR(255) NOT NULL,
                volume VARCHAR(255) NOT NULL,
                description TEXT,
                model_json JSONB NOT NULL,
                pipeline_script TEXT,
                pipeline_config TEXT,
                created_by VARCHAR(255),
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW()
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_data_models_catalog_schema
            ON data_models(catalog, schema_name)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_data_models_created_by
            ON data_models(created_by)
        """)

    def save_model(self, name, model_json, model_type, catalog, schema_name,
                   volume, description=None, created_by=None):
        conn = self._get_connection()
        try:
            self._ensure_table(conn)
            model_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO data_models
                    (id, name, model_type, catalog, schema_name, volume,
                     description, model_json, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                """,
                (model_id, name, model_type, catalog, schema_name, volume,
                 description, json.dumps(model_json), created_by),
            )
            return {"id": model_id, "name": name}
        finally:
            conn.close()

    def list_models(self, catalog=None, schema_name=None):
        conn = self._get_connection()
        try:
            self._ensure_table(conn)
            query = """
                SELECT id, name, model_type, catalog, schema_name, volume,
                       description, created_by, created_at, updated_at,
                       pipeline_script IS NOT NULL AS has_pipeline
                FROM data_models
            """
            params = []
            conditions = []
            if catalog:
                conditions.append("catalog = %s")
                params.append(catalog)
            if schema_name:
                conditions.append("schema_name = %s")
                params.append(schema_name)
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY created_at DESC"

            cur = conn.execute(query, params)
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]
            models = []
            for row in rows:
                m = dict(zip(cols, row))
                m["id"] = str(m["id"])
                m["created_at"] = m["created_at"].isoformat() if m["created_at"] else None
                m["updated_at"] = m["updated_at"].isoformat() if m["updated_at"] else None
                models.append(m)
            return models
        finally:
            conn.close()

    def get_model(self, model_id):
        conn = self._get_connection()
        try:
            self._ensure_table(conn)
            cur = conn.execute(
                """
                SELECT id, name, model_type, catalog, schema_name, volume,
                       description, model_json, pipeline_script, pipeline_config,
                       created_by, created_at, updated_at
                FROM data_models WHERE id = %s
                """,
                (model_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [desc[0] for desc in cur.description]
            m = dict(zip(cols, row))
            m["id"] = str(m["id"])
            m["created_at"] = m["created_at"].isoformat() if m["created_at"] else None
            m["updated_at"] = m["updated_at"].isoformat() if m["updated_at"] else None
            return m
        finally:
            conn.close()

    def delete_model(self, model_id):
        conn = self._get_connection()
        try:
            cur = conn.execute(
                "DELETE FROM data_models WHERE id = %s", (model_id,)
            )
            return cur.rowcount > 0
        finally:
            conn.close()

    def update_pipeline(self, model_id, pipeline_script, pipeline_config):
        conn = self._get_connection()
        try:
            conn.execute(
                """
                UPDATE data_models
                SET pipeline_script = %s, pipeline_config = %s, updated_at = NOW()
                WHERE id = %s
                """,
                (pipeline_script, pipeline_config, model_id),
            )
            return True
        finally:
            conn.close()


# Singleton instance
_client = None


def get_lakebase_client():
    global _client
    if _client is None:
        _client = LakebaseClient()
    return _client
