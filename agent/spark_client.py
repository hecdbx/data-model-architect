"""
Spark Client — Manages a PySpark session connected to Databricks
serverless compute via Databricks Connect.

This module provides a singleton SparkSession that executes PySpark
commands remotely on Databricks serverless compute. All data reading
(CSV, JSON, Parquet, etc.) is done server-side — no local file downloads.

Usage:
    from agent.spark_client import get_spark

    spark = get_spark()
    df = spark.read.csv("/Volumes/catalog/schema/volume/data.csv", header=True, inferSchema=True)
    df.show()

Environment variables:
    DATABRICKS_HOST    — Workspace URL (e.g. https://xxx.cloud.databricks.com)
    DATABRICKS_TOKEN   — Personal access token (or OAuth token)
    DATABRICKS_CLUSTER_ID — (optional) Specific cluster ID; if not set, uses serverless
"""

import os
import threading

_spark_session = None
_lock = threading.Lock()


def get_spark():
    """
    Return a singleton SparkSession connected to Databricks serverless compute.

    Uses Databricks Connect to establish a remote PySpark session.
    The session is reused across calls (thread-safe singleton).

    Falls back to a local SparkSession if already running inside a
    Databricks notebook (where spark is already available).
    """
    global _spark_session

    if _spark_session is not None:
        return _spark_session

    with _lock:
        # Double-check after acquiring lock
        if _spark_session is not None:
            return _spark_session

        # ── Try 1: Already inside Databricks (notebook / job) ───────
        try:
            from pyspark.sql import SparkSession
            existing = SparkSession.getActiveSession()
            if existing is not None:
                _spark_session = existing
                return _spark_session
        except Exception:
            pass

        # ── Try 2: Databricks Connect to serverless ─────────────────
        from databricks.connect import DatabricksSession

        host = os.environ.get("DATABRICKS_HOST", "")
        token = os.environ.get("DATABRICKS_TOKEN", "")
        cluster_id = os.environ.get("DATABRICKS_CLUSTER_ID", "")

        builder = DatabricksSession.builder

        if host:
            builder = builder.host(host)
        if token:
            builder = builder.token(token)

        if cluster_id:
            # Connect to a specific cluster
            builder = builder.clusterId(cluster_id)
        else:
            # Use serverless compute (no cluster needed)
            builder = builder.serverless(True)

        _spark_session = builder.getOrCreate()
        return _spark_session


def reset_spark():
    """Reset the cached SparkSession (useful for testing or reconnection)."""
    global _spark_session
    with _lock:
        if _spark_session is not None:
            try:
                _spark_session.stop()
            except Exception:
                pass
            _spark_session = None
