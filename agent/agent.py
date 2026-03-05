"""
Data Modeling AI Agent using LangChain + ChatDatabricks (Claude 4.6 Opus).

Orchestrates the AI agent that:
1. Uses Databricks SDK to list files in Unity Catalog volumes
2. Uses PySpark on serverless compute (Databricks Connect) to read data samples
3. Sends context to Claude 4.6 Opus via Databricks Foundation Model API
4. Parses the model JSON and generates a Python creation script

The agent tools execute PySpark commands remotely on Databricks serverless
compute — no local file processing is needed.

Two modes are supported:
- **Direct tools** (default): Uses custom @tool-decorated functions that call
  PySpark via Databricks Connect. No UC function registration needed.
- **UC tools**: Uses UCFunctionToolkit with pre-registered UC functions.
  Requires running setup_tools.py first.
"""

import os
import json
import re
from typing import Optional

from .prompts import SYSTEM_PROMPT, MODEL_TYPE_INSTRUCTIONS, SDP_PIPELINE_SYSTEM_PROMPT, SDP_PIPELINE_USER_PROMPT_TEMPLATE
from .tools import (
    get_tool_names,
    list_volume_files,
    read_file_sample,
    get_volume_snapshot,
    TOOLS_CATALOG,
    TOOLS_SCHEMA,
)


# ─── LLM Configuration ─────────────────────────────────────────────
LLM_ENDPOINT_NAME = os.environ.get("SERVING_ENDPOINT", "databricks-claude-opus-4-6")

# Tool mode: "direct" (PySpark via Databricks Connect) or "uc" (UCFunctionToolkit)
TOOL_MODE = os.environ.get("TOOL_MODE", "direct")


def _create_direct_tools():
    """
    Create LangChain tools that execute PySpark on serverless compute
    via Databricks Connect. No UC function registration required.
    """
    from langchain_core.tools import StructuredTool
    from pydantic import BaseModel, Field

    class ListVolumeFilesInput(BaseModel):
        volume_path: str = Field(
            description="Full volume path: /Volumes/<catalog>/<schema>/<volume>"
        )

    class ReadFileSampleInput(BaseModel):
        file_path: str = Field(
            description="Full path to file: /Volumes/<catalog>/<schema>/<volume>/file.ext"
        )
        max_rows: int = Field(
            default=30,
            description="Maximum number of sample rows to return"
        )

    class GetVolumeSnapshotInput(BaseModel):
        catalog: str = Field(description="Unity Catalog catalog name")
        schema: str = Field(description="Schema name")
        volume: str = Field(description="Volume name")

    tools = [
        StructuredTool(
            name="list_volume_files",
            description=(
                "Lists all files and directories inside a Unity Catalog volume path. "
                "Returns JSON with file names, paths, sizes, and directory flags. "
                "Use this to explore what data files exist before reading."
            ),
            func=list_volume_files,
            args_schema=ListVolumeFilesInput,
        ),
        StructuredTool(
            name="read_file_sample",
            description=(
                "Reads a sample of a data file using PySpark on serverless compute. "
                "Spark natively handles CSV, JSON, Parquet, ORC, Avro with full "
                "schema inference. Returns JSON with columns, types, and sample rows."
            ),
            func=read_file_sample,
            args_schema=ReadFileSampleInput,
        ),
        StructuredTool(
            name="get_volume_snapshot",
            description=(
                "Scans an entire Unity Catalog volume: lists all files (SDK) then "
                "reads schema + sample data from every supported file using PySpark "
                "on serverless compute. Returns a comprehensive snapshot for modeling."
            ),
            func=get_volume_snapshot,
            args_schema=GetVolumeSnapshotInput,
        ),
    ]

    return tools


def _create_uc_tools(catalog: str = None, schema: str = None):
    """
    Create LangChain tools from UC functions via UCFunctionToolkit.
    Requires UC functions to be registered first (run setup_tools.py).
    """
    from databricks_langchain import UCFunctionToolkit

    cat = catalog or TOOLS_CATALOG
    sch = schema or TOOLS_SCHEMA
    tool_names = get_tool_names(cat, sch)
    toolkit = UCFunctionToolkit(function_names=tool_names)
    return toolkit.tools


def create_agent(catalog: str = None, schema: str = None, user_token: str = None):
    """
    Create a LangGraph ReAct agent with:
    - ChatDatabricks LLM (Claude 4.6 Opus foundation model)
    - Tools: either direct PySpark tools or UCFunctionToolkit (configurable)
    - Data modeling system prompt

    Uses langgraph.prebuilt.create_react_agent (modern LangChain 0.3+ approach).

    Args:
        catalog: Catalog (used for UC tool mode).
        schema: Schema (used for UC tool mode).
        user_token: Optional user OAuth token for user-scoped LLM calls.

    Returns:
        A compiled LangGraph agent ready to invoke.
    """
    from langgraph.prebuilt import create_react_agent
    from databricks_langchain import ChatDatabricks
    import mlflow

    # ── Initialize the LLM ──────────────────────────────────────────
    llm_kwargs = {
        "endpoint": LLM_ENDPOINT_NAME,
        "temperature": 0.1,
        "max_tokens": 32000,
    }
    if user_token:
        llm_kwargs["api_key"] = user_token
    llm = ChatDatabricks(**llm_kwargs)

    # ── Load tools based on mode ────────────────────────────────────
    if TOOL_MODE == "uc":
        tools = _create_uc_tools(catalog, schema)
        print(f"Agent using UC tools from {catalog or TOOLS_CATALOG}.{schema or TOOLS_SCHEMA}")
    else:
        tools = _create_direct_tools()
        print("Agent using direct PySpark tools (Databricks Connect serverless)")

    # ── Enable MLflow auto-tracing ──────────────────────────────────
    try:
        mlflow.langchain.autolog()
    except Exception:
        pass  # Non-critical if MLflow is not configured

    # ── Create the ReAct agent ───────────────────────────────────────
    agent = create_react_agent(llm, tools)
    return agent


def run_agent_with_tools(
    catalog: str,
    schema: str,
    volume: str,
    model_type: str = "medallion",
    tools_catalog: str = None,
    tools_schema: str = None,
    user_token: str = None,
) -> dict:
    """
    Run the full agent pipeline:
    1. Create the LangChain agent with PySpark tools (or UC tools)
    2. Build the user prompt with volume info and model type instructions
    3. Invoke the agent — it will use PySpark on serverless compute to
       read data files, infer schemas, and sample rows
    4. Parse the JSON data model from the response
    5. Generate the Python creation script

    Args:
        catalog: Unity Catalog catalog containing the data volume.
        schema: Schema containing the data volume.
        volume: Name of the volume to analyze.
        model_type: One of 'medallion', 'star_schema', 'data_vault'.
        tools_catalog: Catalog where UC tools are registered (UC mode only).
        tools_schema: Schema where UC tools are registered (UC mode only).

    Returns:
        dict with 'success', 'model', 'raw_response' on success,
        or 'error' on failure.
    """
    try:
        # Step 1: Create the agent
        agent = create_agent(tools_catalog, tools_schema, user_token=user_token)

        # Step 2: Build the user message
        model_instruction = MODEL_TYPE_INSTRUCTIONS.get(
            model_type, MODEL_TYPE_INSTRUCTIONS["medallion"]
        )

        user_input = f"""I need you to analyze raw data files in a Unity Catalog volume and design a data model.

## Volume to Analyze
- **Catalog**: {catalog}
- **Schema**: {schema}
- **Volume**: {volume}
- **Full path**: /Volumes/{catalog}/{schema}/{volume}

## Requested Model Type: {model_type.replace('_', ' ').title()}

## Instructions
{model_instruction}

## Steps to Follow
1. First, use the `get_volume_snapshot` tool with catalog="{catalog}", schema="{schema}", volume="{volume}" to scan all files in the volume and get their schemas and sample data.
2. If the snapshot is incomplete or you need more detail on specific files, use `list_volume_files` to browse and `read_file_sample` to inspect individual files.
3. Analyze all the data — identify entities, relationships, keys, data types, and business domains.
4. Design the complete {model_type.replace('_', ' ')} data model.
5. Return ONLY the JSON model specification as described in your system instructions. No extra text before or after the JSON.
"""

        # Step 3: Invoke the agent (langgraph returns messages list)
        # System prompt is passed as first message — compatible with all langgraph versions
        result = agent.invoke(
            {"messages": [("system", SYSTEM_PROMPT), ("user", user_input)]},
            config={"recursion_limit": 30},
        )

        # Extract the final AI message content.
        # With langgraph + Claude, .content can be a list of blocks or a plain string.
        last_msg = result["messages"][-1]
        content = last_msg.content
        if isinstance(content, list):
            # Extract all text blocks and join them
            raw_response = "\n".join(
                block["text"] if isinstance(block, dict) else str(block)
                for block in content
                if not isinstance(block, dict) or block.get("type") == "text"
            )
        else:
            raw_response = str(content) if content else ""

        # Log the raw response for debugging
        print(f"[agent] Raw response length: {len(raw_response)}")
        print(f"[agent] Raw response preview: {raw_response[:500]}")

        # Step 4: Parse the model JSON
        model = parse_model_response(raw_response)

        if model:
            # Step 5: Generate creation script
            model["creation_script"] = generate_creation_script(
                model, catalog, schema
            )
            return {
                "success": True,
                "model": model,
                "raw_response": raw_response,
            }
        else:
            print(f"[agent] FULL raw response (parse failed):\n{raw_response}")
            return {
                "error": "Failed to parse data model from LLM response",
                "raw_response": raw_response,
            }

    except Exception as e:
        return {"error": f"Agent error: {str(e)}"}


# ═══════════════════════════════════════════════════════════════════
# Response Parsing
# ═══════════════════════════════════════════════════════════════════
def parse_model_response(content: str) -> Optional[dict]:
    """
    Parse the JSON data model from the LLM response.
    Handles raw JSON, JSON in markdown code blocks, and embedded JSON.
    """
    if not content:
        return None

    # Try direct JSON parse
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # Try to extract JSON from markdown code blocks
    json_patterns = [
        r"```json\s*\n(.*?)\n\s*```",
        r"```json(.*?)```",
        r"```\s*\n(.*?)\n\s*```",
        r"```(.*?)```",
    ]

    for pattern in json_patterns:
        matches = re.findall(pattern, content, re.DOTALL)
        for match in matches:
            match = match.strip()
            try:
                parsed = json.loads(match)
                if isinstance(parsed, dict) and ("entities" in parsed or "model_type" in parsed):
                    return parsed
            except json.JSONDecodeError:
                continue

    # Last resort: find the largest JSON object in the text
    brace_depth = 0
    start = -1
    candidates = []

    for i, char in enumerate(content):
        if char == "{":
            if brace_depth == 0:
                start = i
            brace_depth += 1
        elif char == "}":
            brace_depth -= 1
            if brace_depth == 0 and start >= 0:
                candidates.append(content[start : i + 1])
                start = -1

    # Try the longest candidates first — accept any that have "entities" or "model_type"
    candidates.sort(key=len, reverse=True)
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and ("entities" in parsed or "model_type" in parsed):
                return parsed
        except json.JSONDecodeError:
            continue

    return None


# ═══════════════════════════════════════════════════════════════════
# Script Generation
# ═══════════════════════════════════════════════════════════════════
def generate_creation_script(
    model: dict, target_catalog: str, target_schema: str
) -> str:
    """
    Generate a Python/PySpark script that creates all the tables
    in Unity Catalog based on the data model.

    Args:
        model: The parsed data model dict with 'entities'.
        target_catalog: Target catalog for table creation.
        target_schema: Target schema for table creation.

    Returns:
        A complete Python script string.
    """
    lines = [
        "# =============================================================",
        "# Auto-Generated Data Model Creation Script",
        f"# Model Type: {model.get('model_type', 'unknown').replace('_', ' ').title()}",
        f"# Target: {target_catalog}.{target_schema}",
        "# =============================================================",
        "# Run this notebook on Databricks Serverless or any cluster (Runtime 13+)",
        "#",
        "# NOTE: spark is pre-initialized by Databricks — do NOT create a SparkSession.",
        "# This script uses spark directly as provided by the Databricks notebook environment.",
        "",
        f'CATALOG = "{target_catalog}"',
        f'SCHEMA = "{target_schema}"',
        "",
        "# Create schema if not exists",
        "spark.sql(f'CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}')",
        "",
    ]

    def _escape_fstring(s: str) -> str:
        """Escape { and } in user-provided strings so they are safe inside f-strings."""
        return s.replace("{", "{{").replace("}", "}}")

    # Type mapping for Spark SQL
    type_map = {
        "STRING": "STRING",
        "INT": "INT",
        "INTEGER": "INT",
        "BIGINT": "BIGINT",
        "LONG": "BIGINT",
        "DOUBLE": "DOUBLE",
        "FLOAT": "FLOAT",
        "BOOLEAN": "BOOLEAN",
        "DATE": "DATE",
        "TIMESTAMP": "TIMESTAMP",
    }

    for entity in model.get("entities", []):
        table_name = entity["name"]
        description = _escape_fstring(entity.get("description", "").replace("'", "\\'"))

        lines.append(f"# --- {table_name} ---")
        lines.append(f"print('Creating table: {table_name}...')")

        # Build CREATE TABLE statement
        col_defs = []
        for col in entity.get("columns", []):
            col_name = col["name"]
            col_type = col.get("type", "STRING").upper()

            # Handle DECIMAL types
            if not col_type.startswith("DECIMAL"):
                col_type = type_map.get(col_type, col_type)

            nullable = "NOT NULL" if not col.get("nullable", True) else ""
            comment = _escape_fstring(col.get("description", "").replace("'", "\\'"))

            col_def = f"    {col_name} {col_type}"
            if nullable:
                col_def += f" {nullable}"
            if comment:
                col_def += f" COMMENT '{comment}'"
            col_defs.append(col_def)

        col_str = ",\\n".join(col_defs)

        # Build the CREATE TABLE SQL
        create_sql = f"CREATE TABLE IF NOT EXISTS {{CATALOG}}.{{SCHEMA}}.{table_name} (\\n{col_str}\\n)"
        create_sql += " USING DELTA"

        if description:
            create_sql += f"\\nCOMMENT '{description}'"

        # Add partitioning
        partition_cols = entity.get("partition_by", [])
        if partition_cols:
            partition_str = ", ".join(partition_cols)
            create_sql += f"\\nPARTITIONED BY ({partition_str})"

        # Add clustering (Liquid Clustering)
        cluster_cols = entity.get("cluster_by", [])
        if cluster_cols:
            cluster_str = ", ".join(cluster_cols)
            create_sql += f"\\nCLUSTER BY ({cluster_str})"

        # Add tags as table properties
        tags = entity.get("tags", {})
        if tags:
            tag_strs = [f"'{_escape_fstring(k)}' = '{_escape_fstring(v)}'" for k, v in tags.items()]
            create_sql += f"\\nTBLPROPERTIES ({', '.join(tag_strs)})"

        lines.append(f'spark.sql(f"""{create_sql}""")')
        lines.append("")

        # Add primary key constraints (ALTER TABLE)
        pk_cols = entity.get("primary_key", [])
        if pk_cols:
            pk_str = ", ".join(pk_cols)
            lines.append(
                f"try:\n"
                f'    spark.sql(f"ALTER TABLE {{CATALOG}}.{{SCHEMA}}.{table_name} '
                f'ADD CONSTRAINT pk_{table_name} PRIMARY KEY ({pk_str})")\n'
                f"except Exception as e:\n"
                f'    print(f"Note: Could not add PK constraint for {table_name}: {{e}}")'
            )
            lines.append("")

        # Add foreign key constraints
        for fk in entity.get("foreign_keys", []):
            fk_cols = ", ".join(fk["columns"])
            ref_table = fk["references_table"]
            ref_cols = ", ".join(fk["references_columns"])
            fk_name = f"fk_{table_name}_{'_'.join(fk['columns'])}"
            lines.append(
                f"try:\n"
                f'    spark.sql(f"ALTER TABLE {{CATALOG}}.{{SCHEMA}}.{table_name} '
                f"ADD CONSTRAINT {fk_name} FOREIGN KEY ({fk_cols}) "
                f'REFERENCES {{CATALOG}}.{{SCHEMA}}.{ref_table} ({ref_cols})")\n'
                f"except Exception as e:\n"
                f'    print(f"Note: Could not add FK constraint {fk_name}: {{e}}")'
            )
            lines.append("")

    entity_count = len(model.get("entities", []))
    lines.extend([
        "",
        "# ============================================================",
        "# Summary",
        "# ============================================================",
        'print("\\n\\u2705 Data model creation complete!")',
        'print(f"Catalog: {CATALOG}")',
        'print(f"Schema: {SCHEMA}")',
        f'print(f"Tables created: {entity_count}")',
        "",
        "# List all created tables",
        "display(spark.sql(f'SHOW TABLES IN {CATALOG}.{SCHEMA}'))",
    ])

    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
# SDP Pipeline Script Generation
# ═══════════════════════════════════════════════════════════════════
def generate_pipeline_script(
    model: dict,
    target_catalog: str,
    target_schema: str,
    source_volume: str,
) -> str:
    """
    Generate a Spark Declarative Pipeline (SDP) Python script that
    ingests from volume files and materializes the data model layers.

    Uses the modern `pyspark.pipelines` (dp) API with best practices:
    - cloudFiles Auto Loader for bronze ingestion
    - CLUSTER BY (Liquid Clustering) instead of PARTITION BY
    - Pipeline configuration parameters for catalog/schema
    - Serverless compute compatible
    """
    model_type = model.get("model_type", "medallion")
    entities = model.get("entities", [])
    lineage = model.get("lineage", [])
    source_analysis = model.get("source_analysis", {})
    files_analyzed = source_analysis.get("files_analyzed", [])

    def _escape(s: str) -> str:
        return s.replace("{", "{{").replace("}", "}}")

    # Build set of all entity names for reference
    entity_names = {e["name"] for e in entities}

    # Build a lookup of known columns per entity (from the model itself)
    entity_columns_map = {}
    for e in entities:
        entity_columns_map[e["name"]] = {c["name"] for c in e.get("columns", [])}

    def _is_file_path(s: str) -> bool:
        """Check if a lineage source is a file path rather than a table name."""
        return s.startswith("/") or s.startswith("dbfs:") or "." in s.rsplit("/", 1)[-1]

    def _find_upstream_table(target_name: str, target_layer: str) -> str | None:
        """
        Find the best upstream pipeline table for a given target entity.
        Resolves lineage chains: if lineage points to a file, find the bronze
        table that ingests that file. If lineage points to a table, use it directly.
        """
        sources = lineage_map.get(target_name, [])
        for src_info in sources:
            src = src_info["source"]
            # If source is already a pipeline entity, use it
            if src in entity_names:
                return src
            # Source is a file path - find the bronze entity that ingests it
            if _is_file_path(src):
                for b in bronze_entities:
                    b_sources = lineage_map.get(b["name"], [])
                    for bs in b_sources:
                        if bs["source"] == src:
                            return b["name"]
                # No exact match - try to find any bronze table with matching filename
                src_basename = src.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
                for b in bronze_entities:
                    if src_basename in b["name"].lower():
                        return b["name"]
        # Fallback: find any entity from the layer below
        layer_order = {"silver": "bronze", "gold": "silver", "fact": "silver",
                       "dimension": "silver", "hub": "bronze", "link": "bronze",
                       "satellite": "bronze"}
        upstream_layer = layer_order.get(target_layer)
        if upstream_layer:
            for e in entities:
                if e.get("layer") == upstream_layer:
                    return e["name"]
        return None

    # Build lineage lookup: target -> list of sources
    lineage_map = {}
    for item in lineage:
        target = item.get("target", "")
        source = item.get("source", "")
        if target and source:
            lineage_map.setdefault(target, []).append({
                "source": source,
                "transformation": item.get("transformation", ""),
            })

    # Classify entities by layer
    bronze_entities = [e for e in entities if e.get("layer") in ("bronze",)]
    silver_entities = [e for e in entities if e.get("layer") in ("silver",)]
    gold_entities = [e for e in entities if e.get("layer") in ("gold", "fact", "dimension")]
    hub_entities = [e for e in entities if e.get("layer") in ("hub",)]
    link_entities = [e for e in entities if e.get("layer") in ("link",)]
    sat_entities = [e for e in entities if e.get("layer") in ("satellite",)]

    lines = []

    # ── Header ──
    lines.extend([
        "# =============================================================",
        "# Spark Declarative Pipeline (SDP) - Auto-Generated",
        f"# Model Type: {model_type.replace('_', ' ').title()}",
        f"# Source: /Volumes/{target_catalog}/{target_schema}/{source_volume}",
        f"# Target: {target_catalog}.{target_schema}",
        "# =============================================================",
        "# This pipeline uses the modern pyspark.pipelines (dp) API.",
        "# Deploy with: databricks bundle deploy && databricks bundle run",
        "# Or create via Databricks Pipelines UI / API.",
        "#",
        "# Requirements: Serverless compute, Unity Catalog enabled",
        "# =============================================================",
        "",
        "from pyspark import pipelines as dp",
        "from pyspark.sql import functions as F",
        "from pyspark.sql.types import *",
        "",
        "# ── Pipeline Configuration Parameters ──────────────────────────",
        "# These are set in the pipeline definition (databricks.yml or UI)",
        "# and accessed at runtime via spark.conf.get().",
        f'CATALOG = spark.conf.get("target_catalog", "{target_catalog}")',
        f'SCHEMA = spark.conf.get("target_schema", "{target_schema}")',
        f'SOURCE_VOLUME = spark.conf.get("source_volume_path", "/Volumes/{target_catalog}/{target_schema}/{source_volume}")',
        f'SCHEMA_LOCATION = spark.conf.get("schema_location_base", "/Volumes/{target_catalog}/{target_schema}/{source_volume}_metadata/schemas")',
        "",
    ])

    # ── Helper to infer file format from filename ──
    def _guess_format(filename: str) -> str:
        lower = filename.lower()
        if lower.endswith(".parquet"):
            return "parquet"
        elif lower.endswith(".json") or lower.endswith(".jsonl"):
            return "json"
        elif lower.endswith(".csv") or lower.endswith(".tsv"):
            return "csv"
        elif lower.endswith(".avro"):
            return "avro"
        elif lower.endswith(".orc"):
            return "orc"
        return "json"

    # ── Helper to build schema hints from entity columns ──
    def _build_schema_hints(entity: dict) -> str:
        hints = []
        for col in entity.get("columns", []):
            name = col["name"]
            # Skip metadata columns we add ourselves
            if name.startswith("_"):
                continue
            col_type = col.get("type", "STRING").upper()
            hints.append(f"{name} {col_type}")
        return ", ".join(hints)

    # ── Helper to get cluster_by columns ──
    def _get_cluster_cols(entity: dict) -> list:
        cluster_cols = entity.get("cluster_by", [])
        if not cluster_cols:
            # Fall back: use PK columns if available
            pk = entity.get("primary_key", [])
            if pk:
                cluster_cols = pk[:3]
        return cluster_cols

    # ══════════════════════════════════════════════════════════════
    # AUTO-GENERATE BRONZE INGESTION (when no bronze layer exists)
    # For star_schema / data_vault models that only define gold-level
    # entities, we need a staging ingestion step from source files.
    # ══════════════════════════════════════════════════════════════
    auto_generated_staging = set()  # Track names so we don't duplicate in bronze section

    if not bronze_entities and (gold_entities or hub_entities):
        # Collect unique source files from lineage
        source_files_set = set()
        for item in lineage:
            src = item.get("source", "")
            if src and _is_file_path(src):
                source_files_set.add(src.rsplit("/", 1)[-1])
        # Also use files_analyzed as fallback
        if not source_files_set and files_analyzed:
            for f in files_analyzed:
                fname = f.rsplit("/", 1)[-1] if "/" in f else f
                source_files_set.add(fname)

        if source_files_set:
            lines.extend([
                "# ══════════════════════════════════════════════════════════════",
                "# STAGING - Raw Ingestion from Volume Files",
                "# (Auto-generated: source model has no bronze layer)",
                "# ══════════════════════════════════════════════════════════════",
                "",
            ])

            for src_file in sorted(source_files_set):
                staging_name = "staging_" + src_file.rsplit(".", 1)[0].lower().replace("-", "_").replace(" ", "_")
                file_format = _guess_format(src_file)

                entity_names.add(staging_name)
                auto_generated_staging.add(staging_name)
                bronze_entities.append({"name": staging_name, "layer": "bronze"})
                lineage_map.setdefault(staging_name, []).append({
                    "source": src_file,
                    "transformation": "Raw ingestion",
                })

                # cloudFiles requires a directory, not a file path.
                # Use a subdirectory named after the file (without extension),
                # or the volume root if there's only one source file.
                src_dir = src_file.rsplit(".", 1)[0]  # e.g. "customer" from "customer.csv"

                lines.append(f'@dp.table(name="{staging_name}", comment="Raw ingestion of {src_file}")')
                lines.append(f"def {staging_name}():")
                lines.append("    return (")
                lines.append(f'        spark.read.format("{file_format}")')
                if file_format == "csv":
                    lines.append('        .option("header", "true")')
                    lines.append('        .option("inferSchema", "true")')
                lines.append(f'        .load(f"{{SOURCE_VOLUME}}/{src_file}")')
                lines.append('        .withColumn("_ingested_at", F.current_timestamp())')
                lines.append("    )")
                lines.append("")
                lines.append("")

    # ══════════════════════════════════════════════════════════════
    # BRONZE LAYER (skip auto-generated staging entities)
    # ══════════════════════════════════════════════════════════════
    original_bronze = [e for e in bronze_entities if e["name"] not in auto_generated_staging]
    if original_bronze:
        lines.extend([
            "# ══════════════════════════════════════════════════════════════",
            "# BRONZE LAYER - Raw Ingestion from Volume Files",
            "# ══════════════════════════════════════════════════════════════",
            "",
        ])

        for entity in original_bronze:
            table_name = entity["name"]
            description = _escape(entity.get("description", ""))
            cluster_cols = _get_cluster_cols(entity)

            # Try to find the source file from lineage
            source_file = None
            for lin in lineage:
                if lin.get("target") == table_name:
                    src = lin.get("source", "")
                    if src and not src.startswith("bronze_") and not src.startswith("silver_"):
                        source_file = src
                        break

            # Extract just the filename from full volume paths
            # e.g. /Volumes/catalog/schema/volume/data.csv -> data.csv
            if source_file and "/" in source_file:
                source_file = source_file.rsplit("/", 1)[-1]

            # Guess format from source file or default
            file_format = _guess_format(source_file or "data.json")

            # Build the cloudFiles path - point to the volume root or specific file
            if source_file:
                source_path = f'f"{{SOURCE_VOLUME}}/{source_file}"'
            else:
                source_path = f'f"{{SOURCE_VOLUME}}/"'

            schema_hints = _build_schema_hints(entity)

            # Build decorator args
            decorator_args = [f'name="{table_name}"']
            if description:
                decorator_args.append(f'comment="{description}"')
            if cluster_cols:
                decorator_args.append(f'cluster_by={cluster_cols}')

            lines.append(f"@dp.table({', '.join(decorator_args)})")
            lines.append(f"def {table_name}():")

            # Use batch read for individual files (cloudFiles requires directories)
            lines.append("    return (")
            lines.append(f'        spark.read.format("{file_format}")')

            if file_format == "csv":
                lines.append('        .option("header", "true")')
                lines.append('        .option("inferSchema", "true")')

            lines.append(f"        .load({source_path})")
            lines.append('        .withColumn("_ingested_at", F.current_timestamp())')
            lines.append("    )")
            lines.append("")
            lines.append("")

    # ══════════════════════════════════════════════════════════════
    # SILVER LAYER
    # ══════════════════════════════════════════════════════════════
    if silver_entities:
        lines.extend([
            "# ══════════════════════════════════════════════════════════════",
            "# SILVER LAYER - Cleaned, Validated, Conformed",
            "# ══════════════════════════════════════════════════════════════",
            "",
        ])

        for entity in silver_entities:
            table_name = entity["name"]
            description = _escape(entity.get("description", ""))
            cluster_cols = _get_cluster_cols(entity)
            columns = entity.get("columns", [])

            # Find source bronze table (resolve file paths to table names)
            source_table = _find_upstream_table(table_name, "silver")

            decorator_args = [f'name="{table_name}"']
            if description:
                decorator_args.append(f'comment="{description}"')
            if cluster_cols:
                decorator_args.append(f'cluster_by={cluster_cols}')

            # Fallback: use first bronze table if no upstream found
            if not source_table and bronze_entities:
                source_table = bronze_entities[0]["name"]

            lines.append(f"@dp.table({', '.join(decorator_args)})")
            lines.append(f"def {table_name}():")

            if source_table:
                lines.append(f'    df = spark.readStream.table("{source_table}")')
            else:
                lines.append(f'    df = spark.readStream.table("staging_data")  # TODO: specify source')

            # Add select with casts for non-metadata columns
            select_cols = []
            for col in columns:
                col_name = col["name"]
                if col_name.startswith("_"):
                    continue
                col_type = col.get("type", "STRING").upper()
                nullable = col.get("nullable", True)
                if not nullable:
                    select_cols.append(
                        f'F.col("{col_name}").cast("{col_type}")'
                    )
                else:
                    select_cols.append(
                        f'F.col("{col_name}").cast("{col_type}")'
                    )

            if select_cols:
                lines.append("    return (")
                lines.append("        df.select(")
                for i, sc in enumerate(select_cols):
                    comma = "," if i < len(select_cols) - 1 else ""
                    lines.append(f"            {sc}{comma}")
                lines.append("        )")

                # Add filter for non-nullable PK columns
                pk_cols = entity.get("primary_key", [])
                if pk_cols:
                    filter_clause = " & ".join([f'F.col("{pk}").isNotNull()' for pk in pk_cols])
                    lines.append(f"        .filter({filter_clause})")

                lines.append('        .dropDuplicates()')
                lines.append("    )")
            else:
                lines.append("    return df")

            lines.append("")
            lines.append("")

    # ══════════════════════════════════════════════════════════════
    # GOLD LAYER (or Fact/Dimension for star schema)
    # ══════════════════════════════════════════════════════════════
    if gold_entities:
        layer_label = "GOLD LAYER - Business-Ready Analytics"
        if model_type == "star_schema":
            layer_label = "STAR SCHEMA - Facts & Dimensions"

        lines.extend([
            "# ══════════════════════════════════════════════════════════════",
            f"# {layer_label}",
            "# ══════════════════════════════════════════════════════════════",
            "",
        ])

        for entity in gold_entities:
            table_name = entity["name"]
            description = _escape(entity.get("description", ""))
            cluster_cols = _get_cluster_cols(entity)
            layer = entity.get("layer", "gold")
            columns = entity.get("columns", [])

            # Find source table (resolve file paths to pipeline table names)
            source_table = _find_upstream_table(table_name, layer)

            decorator_args = [f'name="{table_name}"']
            if description:
                decorator_args.append(f'comment="{description}"')
            if cluster_cols:
                decorator_args.append(f'cluster_by={cluster_cols}')

            # Use materialized_view for dimension/aggregate tables, table for facts
            if layer in ("dimension", "gold"):
                lines.append(f"@dp.materialized_view({', '.join(decorator_args)})")
            else:
                lines.append(f"@dp.table({', '.join(decorator_args)})")

            lines.append(f"def {table_name}():")

            # Fallback: use the first staging/bronze table if no upstream found
            if not source_table and bronze_entities:
                source_table = bronze_entities[0]["name"]

            if source_table:
                if layer == "fact":
                    lines.append(f'    df = spark.readStream.table("{source_table}")')
                else:
                    lines.append(f'    df = spark.read.table("{source_table}")')
            else:
                lines.append(f'    df = spark.read.table("staging_data")  # TODO: specify source')

            # Build withColumn expressions for surrogate keys and derived columns,
            # then select all model columns. This avoids referencing columns that
            # don't exist in the source while adding generated ones.
            generated_cols = []  # (col_name, expression)
            select_cols = []     # columns to select from source as-is

            for col in columns:
                col_name = col["name"]
                if col_name.startswith("_"):
                    continue
                is_surrogate = col_name.endswith("_sk") or (col_name.endswith("_key") and col_name != "business_key")
                col_type = col.get("type", "STRING").upper()

                if is_surrogate:
                    generated_cols.append((col_name, f"F.monotonically_increasing_id()"))
                elif col_name in ("scd_effective_date", "effective_date"):
                    generated_cols.append((col_name, "F.current_date()"))
                elif col_name in ("scd_expiration_date", "expiration_date"):
                    generated_cols.append((col_name, 'F.lit(None).cast("DATE")'))
                elif col_name == "is_current":
                    generated_cols.append((col_name, "F.lit(True)"))
                else:
                    select_cols.append(col_name)

            lines.append("    df = df.select(")
            lines.append("        F.col('*'),")
            for col_name, expr in generated_cols:
                lines.append(f'        {expr}.alias("{col_name}"),')
            lines.append("    )")

            if select_cols or generated_cols:
                all_cols = select_cols + [gc[0] for gc in generated_cols]
                lines.append("    return df.select(")
                for i, cn in enumerate(all_cols):
                    comma = "," if i < len(all_cols) - 1 else ""
                    lines.append(f'        F.col("{cn}"){comma}')
                lines.append("    )")

            lines.append("")
            lines.append("")

    # ══════════════════════════════════════════════════════════════
    # DATA VAULT (Hub/Link/Satellite)
    # ══════════════════════════════════════════════════════════════
    if hub_entities or link_entities or sat_entities:
        lines.extend([
            "# ══════════════════════════════════════════════════════════════",
            "# DATA VAULT 2.0 - Hubs, Links, Satellites",
            "# ══════════════════════════════════════════════════════════════",
            "",
        ])

        for entity in hub_entities + link_entities + sat_entities:
            table_name = entity["name"]
            description = _escape(entity.get("description", ""))
            cluster_cols = _get_cluster_cols(entity)
            layer = entity.get("layer", "hub")

            # Find source table (resolve file paths to pipeline table names)
            source_table = _find_upstream_table(table_name, layer)
            if not source_table and bronze_entities:
                source_table = bronze_entities[0]["name"]

            decorator_args = [f'name="{table_name}"']
            if description:
                decorator_args.append(f'comment="{description}"')
            if cluster_cols:
                decorator_args.append(f'cluster_by={cluster_cols}')

            lines.append(f"@dp.table({', '.join(decorator_args)})")
            lines.append(f"def {table_name}():")

            if source_table:
                lines.append(f'    df = spark.readStream.table("{source_table}")')
            else:
                lines.append(f'    df = spark.readStream.table("staging_data")  # TODO: specify source')

            # Build columns
            col_exprs = []
            for col in entity.get("columns", []):
                col_name = col["name"]
                col_exprs.append(f'F.col("{col_name}")')

            if col_exprs:
                lines.append("    return (")
                lines.append("        df.select(")
                for i, ce in enumerate(col_exprs):
                    comma = "," if i < len(col_exprs) - 1 else ""
                    lines.append(f"            {ce}{comma}")
                lines.append("        )")
                lines.append("    )")
            else:
                lines.append("    return df")

            lines.append("")
            lines.append("")

    return "\n".join(lines)


def generate_pipeline_config(
    model: dict,
    target_catalog: str,
    target_schema: str,
    source_volume: str,
    pipeline_name: str = None,
) -> str:
    """
    Generate a Databricks Asset Bundle pipeline YAML configuration
    for the SDP pipeline.
    """
    model_type = model.get("model_type", "medallion")
    name = pipeline_name or f"{target_schema}_{model_type}_pipeline"

    config = f"""# Pipeline resource definition for Databricks Asset Bundles
# Deploy with: databricks bundle deploy && databricks bundle run {name}

resources:
  pipelines:
    {name}:
      name: "{name}"
      catalog: "{target_catalog}"
      target: "{target_schema}"
      libraries:
        - file:
            path: ./src/pipeline.py
      configuration:
        target_catalog: "{target_catalog}"
        target_schema: "{target_schema}"
        source_volume_path: "/Volumes/{target_catalog}/{target_schema}/{source_volume}"
        schema_location_base: "/Volumes/{target_catalog}/{target_schema}/{source_volume}_metadata/schemas"
      development: true
      serverless: true
      continuous: false
      channel: "PREVIEW"
"""
    return config


# ═══════════════════════════════════════════════════════════════════
# LLM-Based SDP Pipeline Generation
# ═══════════════════════════════════════════════════════════════════
def generate_pipeline_with_llm(
    model: dict,
    target_catalog: str,
    target_schema: str,
    source_volume: str,
    user_token: str = None,
) -> dict:
    """
    Generate an SDP pipeline by invoking Claude Opus with the SDP skill
    documentation as context. Returns both the Python script and YAML config.

    Args:
        model: The parsed data model dict with 'entities', 'lineage', etc.
        target_catalog: Target Unity Catalog catalog.
        target_schema: Target schema.
        source_volume: Source volume name.

    Returns:
        dict with 'pipeline_script' and 'pipeline_config' on success,
        or 'error' on failure.
    """
    from databricks_langchain import ChatDatabricks

    try:
        llm_kwargs = {
            "endpoint": LLM_ENDPOINT_NAME,
            "temperature": 0.1,
            "max_tokens": 32000,
        }
        if user_token:
            llm_kwargs["api_key"] = user_token
        llm = ChatDatabricks(**llm_kwargs)

        model_json = json.dumps(model, indent=2, default=str)
        model_type = model.get("model_type", "medallion")

        user_prompt = SDP_PIPELINE_USER_PROMPT_TEMPLATE.format(
            catalog=target_catalog,
            schema=target_schema,
            volume=source_volume,
            model_json=model_json,
            model_type=model_type,
        )

        messages = [
            ("system", SDP_PIPELINE_SYSTEM_PROMPT),
            ("user", user_prompt),
        ]

        print("[pipeline-llm] Invoking Claude Opus for SDP pipeline generation...")
        response = llm.invoke(messages)

        content = response.content
        if isinstance(content, list):
            content = "\n".join(
                block["text"] if isinstance(block, dict) else str(block)
                for block in content
                if not isinstance(block, dict) or block.get("type") == "text"
            )
        else:
            content = str(content) if content else ""

        print(f"[pipeline-llm] Response length: {len(content)}")

        # Strip markdown code blocks if the LLM wrapped them
        content = content.strip()
        if content.startswith("```python"):
            content = content[len("```python"):].strip()
        if content.startswith("```"):
            content = content[3:].strip()
        if content.endswith("```"):
            content = content[:-3].strip()

        # Split on the delimiter
        delimiter = "---YAML_CONFIG---"
        if delimiter in content:
            parts = content.split(delimiter, 1)
            pipeline_script = parts[0].strip()
            pipeline_config = parts[1].strip()
            # Strip any markdown from YAML part
            if pipeline_config.startswith("```yaml"):
                pipeline_config = pipeline_config[len("```yaml"):].strip()
            if pipeline_config.startswith("```"):
                pipeline_config = pipeline_config[3:].strip()
            if pipeline_config.endswith("```"):
                pipeline_config = pipeline_config[:-3].strip()
        else:
            # No delimiter found - treat entire content as script, generate config
            pipeline_script = content
            pipeline_config = generate_pipeline_config(
                model, target_catalog, target_schema, source_volume
            )

        return {
            "pipeline_script": pipeline_script,
            "pipeline_config": pipeline_config,
        }

    except Exception as e:
        print(f"[pipeline-llm] Error: {e}")
        return {"error": f"Pipeline generation failed: {str(e)}"}
