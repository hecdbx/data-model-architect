"""
Unity Catalog Volume Tools for the Data Modeling Agent.

This module provides tools that:
- Use the Databricks SDK (REST API) to list catalogs, schemas, volumes, files
- Use PySpark on Databricks serverless compute (via Databricks Connect) to
  read data file samples with full schema inference

The PySpark approach means:
- No local file downloads — data stays in the lakehouse
- Spark's native readers handle CSV, JSON, Parquet, ORC, Avro, Delta, etc.
- Schema inference is done by Spark (accurate types, not string heuristics)
- Works with large files (only reads a sample)

These functions are also registered as Unity Catalog functions
(via create_python_function) so the LangChain agent can call them
through UCFunctionToolkit.
"""

import os
import json

# ─── Configuration ──────────────────────────────────────────────────
TOOLS_CATALOG = os.environ.get("TOOLS_CATALOG", "main")
TOOLS_SCHEMA = os.environ.get("TOOLS_SCHEMA", "data_model_agent")


# ═══════════════════════════════════════════════════════════════════
# Spark-based data reading (executed on serverless compute)
# ═══════════════════════════════════════════════════════════════════

def _get_spark():
    """
    Get a SparkSession — works in both contexts:
    - Flask app: uses Databricks Connect to serverless compute
    - Databricks notebook: uses the existing SparkSession
    """
    from agent.spark_client import get_spark
    return get_spark()


def _spark_type_to_string(spark_type) -> str:
    """Convert a PySpark DataType to a readable SQL-like type string."""
    type_name = type(spark_type).__name__
    mapping = {
        "StringType": "STRING",
        "IntegerType": "INT",
        "LongType": "BIGINT",
        "ShortType": "SMALLINT",
        "ByteType": "TINYINT",
        "FloatType": "FLOAT",
        "DoubleType": "DOUBLE",
        "BooleanType": "BOOLEAN",
        "DateType": "DATE",
        "TimestampType": "TIMESTAMP",
        "TimestampNTZType": "TIMESTAMP_NTZ",
        "BinaryType": "BINARY",
        "NullType": "NULL",
    }
    if type_name in mapping:
        return mapping[type_name]
    if type_name == "DecimalType":
        return f"DECIMAL({spark_type.precision},{spark_type.scale})"
    if type_name == "ArrayType":
        return f"ARRAY<{_spark_type_to_string(spark_type.elementType)}>"
    if type_name == "MapType":
        return f"MAP<{_spark_type_to_string(spark_type.keyType)},{_spark_type_to_string(spark_type.valueType)}>"
    if type_name == "StructType":
        fields = ", ".join(
            f"{f.name}: {_spark_type_to_string(f.dataType)}" for f in spark_type.fields
        )
        return f"STRUCT<{fields}>"
    return str(spark_type)


# ═══════════════════════════════════════════════════════════════════
# Tool: list_volume_files
# ═══════════════════════════════════════════════════════════════════

def list_volume_files(volume_path: str, _ws_client=None) -> str:
    """
    Lists all files and directories inside a Unity Catalog volume path.
    Uses the Databricks SDK REST API to enumerate directory contents.
    Returns a JSON string with file names, paths, sizes, and directory flags.

    Args:
        volume_path (str): The full volume path to list, in the format
            /Volumes/<catalog>/<schema>/<volume> or a subdirectory within it.
            Example: /Volumes/my_catalog/my_schema/raw_data

    Returns:
        str: A JSON string with keys 'files' (list of file info objects
            with name, path, is_directory, file_size), 'count' (total
            number of entries), and 'path' (the queried path).
            Returns an error JSON if the path is invalid or inaccessible.
    """
    from databricks.sdk import WorkspaceClient

    try:
        w = _ws_client or WorkspaceClient()
        files = []
        for f in w.files.list_directory_contents(directory_path=volume_path):
            files.append({
                "name": f.name,
                "path": f.path,
                "is_directory": f.is_directory,
                "file_size": f.file_size if hasattr(f, "file_size") and f.file_size else None,
            })
        return json.dumps({
            "files": files,
            "count": len(files),
            "path": volume_path,
        })
    except Exception as e:
        return json.dumps({"error": str(e), "path": volume_path})


# ═══════════════════════════════════════════════════════════════════
# Tool: read_file_sample  (PySpark on serverless compute)
# ═══════════════════════════════════════════════════════════════════

def read_file_sample(file_path: str, max_rows: int = 30) -> str:
    """
    Reads a sample of a data file from a Unity Catalog volume by executing
    PySpark on Databricks serverless compute via Databricks Connect.
    Spark's native readers handle schema inference and data parsing
    for CSV, TSV, JSON, JSONL, Parquet, ORC, Avro, and Delta formats.

    Args:
        file_path (str): The full path to the file inside a Unity Catalog
            volume, in the format /Volumes/<catalog>/<schema>/<volume>/filename.ext.
            Example: /Volumes/main/raw/landing/customers.csv
        max_rows (int): Maximum number of sample rows to return. Defaults to 30.
            Keep this small to avoid overwhelming the context window.

    Returns:
        str: A JSON string containing:
            - file_path: the original file path
            - file_type: detected file extension
            - columns: list of column names
            - schema_info: dict mapping column names to their Spark SQL data types
            - sample_rows: list of dicts, each representing one row of data
            - row_count_sample: number of sample rows returned
            - total_columns: total number of columns
            Returns an error JSON if the file cannot be read.
    """
    try:
        spark = _get_spark()
        file_ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""

        result = {
            "file_path": file_path,
            "file_type": file_ext,
            "columns": [],
            "sample_rows": [],
            "row_count_sample": 0,
            "schema_info": {},
            "total_columns": 0,
        }

        # ── Read the file using the appropriate Spark reader ────────
        df = None

        if file_ext in ("csv", "tsv", "txt"):
            separator = "\t" if file_ext == "tsv" else ","
            df = spark.read.format("csv").options(
                header="true",
                inferSchema="true",
                sep=separator,
                multiLine="true",
                escape='"',
                maxColumns="2048",
            ).load(file_path)

        elif file_ext == "parquet":
            df = spark.read.parquet(file_path)

        elif file_ext in ("json", "jsonl"):
            df = spark.read.format("json").options(
                multiLine=(file_ext == "json"),
                inferSchema="true",
            ).load(file_path)

        elif file_ext == "orc":
            df = spark.read.orc(file_path)

        elif file_ext == "avro":
            df = spark.read.format("avro").load(file_path)

        elif file_ext == "delta":
            df = spark.read.format("delta").load(file_path)

        else:
            # Fallback: try reading as text
            df = spark.read.text(file_path)

        if df is None:
            return json.dumps({"error": f"Unsupported file format: {file_ext}", "file_path": file_path})

        # ── Extract schema ──────────────────────────────────────────
        schema_fields = df.schema.fields
        result["columns"] = [f.name for f in schema_fields]
        result["total_columns"] = len(schema_fields)
        result["schema_info"] = {
            f.name: _spark_type_to_string(f.dataType) for f in schema_fields
        }

        # ── Get sample rows (executed on serverless compute) ────────
        sample_df = df.limit(max_rows)
        sample_pandas = sample_df.toPandas()

        # Convert to list of dicts for JSON serialization
        result["sample_rows"] = json.loads(
            sample_pandas.to_json(orient="records", default_handler=str, date_format="iso")
        )
        result["row_count_sample"] = len(result["sample_rows"])

        return json.dumps(result, default=str)

    except Exception as e:
        return json.dumps({"error": str(e), "file_path": file_path})


# ═══════════════════════════════════════════════════════════════════
# Tool: get_volume_snapshot  (SDK listing + PySpark reading)
# ═══════════════════════════════════════════════════════════════════

def get_volume_snapshot(catalog: str, schema: str, volume: str, _ws_client=None) -> str:
    """
    Scans all files in a Unity Catalog volume and returns a comprehensive
    snapshot. Uses the Databricks SDK to list files, then PySpark on
    serverless compute (via Databricks Connect) to read schema and sample
    data from every supported file.

    Args:
        catalog (str): The name of the Unity Catalog catalog containing the volume.
            Example: main
        schema (str): The name of the schema (database) containing the volume.
            Example: raw_data
        volume (str): The name of the volume to scan.
            Example: landing_zone

    Returns:
        str: A JSON string containing:
            - volume: dict with catalog, schema, volume, and path info
            - files: list of all files found in the volume
            - data_sources: list of file samples with columns, types, and rows
            - total_data_sources: count of data files successfully sampled
            Returns an error JSON if the volume is inaccessible.
    """
    from databricks.sdk import WorkspaceClient

    volume_path = f"/Volumes/{catalog}/{schema}/{volume}"

    snapshot = {
        "volume": {
            "catalog": catalog,
            "schema": schema,
            "volume": volume,
            "path": volume_path,
        },
        "files": [],
        "data_sources": [],
    }

    supported_ext = {"csv", "tsv", "json", "jsonl", "parquet", "orc", "avro", "txt"}

    try:
        w = _ws_client or WorkspaceClient()

        # ── List top-level files via SDK ────────────────────────────
        top_files = []
        for f in w.files.list_directory_contents(directory_path=volume_path):
            top_files.append({
                "name": f.name,
                "path": f.path,
                "is_directory": f.is_directory,
                "file_size": f.file_size if hasattr(f, "file_size") and f.file_size else None,
            })

        snapshot["files"] = top_files

        # ── Collect all data file paths ─────────────────────────────
        data_file_paths = []

        for f in top_files:
            if f.get("is_directory"):
                # One level of recursion into subdirectories
                try:
                    for sf in w.files.list_directory_contents(directory_path=f["path"]):
                        if not sf.is_directory:
                            ext = sf.name.rsplit(".", 1)[-1].lower() if "." in sf.name else ""
                            if ext in supported_ext:
                                data_file_paths.append(sf.path)
                except Exception:
                    pass
            else:
                ext = f["name"].rsplit(".", 1)[-1].lower() if "." in f["name"] else ""
                if ext in supported_ext:
                    data_file_paths.append(f["path"])

        # ── Read samples via PySpark on serverless ──────────────────
        for fpath in data_file_paths:
            try:
                sample_str = read_file_sample(fpath, max_rows=20)
                sample = json.loads(sample_str)
                if "error" not in sample:
                    snapshot["data_sources"].append(sample)
            except Exception:
                pass

        snapshot["total_data_sources"] = len(snapshot["data_sources"])
        return json.dumps(snapshot, default=str)

    except Exception as e:
        return json.dumps({"error": str(e)})


# ═══════════════════════════════════════════════════════════════════
# UC Function Registration (optional — for UCFunctionToolkit approach)
# ═══════════════════════════════════════════════════════════════════

def _uc_list_volume_files(volume_path: str) -> str:
    """
    Lists all files and directories inside a Unity Catalog volume path.
    Uses the Databricks SDK REST API. Returns a JSON string with file
    names, paths, sizes, and whether each entry is a directory.

    Args:
        volume_path (str): Full volume path in the format
            /Volumes/<catalog>/<schema>/<volume>.
            Example: /Volumes/my_catalog/my_schema/raw_data

    Returns:
        str: JSON string with 'files', 'count', 'path' keys.
    """
    import json
    from databricks.sdk import WorkspaceClient

    try:
        w = WorkspaceClient()
        files = []
        for f in w.files.list_directory_contents(directory_path=volume_path):
            files.append({
                "name": f.name,
                "path": f.path,
                "is_directory": f.is_directory,
                "file_size": f.file_size if hasattr(f, "file_size") and f.file_size else None,
            })
        return json.dumps({"files": files, "count": len(files), "path": volume_path})
    except Exception as e:
        return json.dumps({"error": str(e), "path": volume_path})


def _uc_read_file_sample(file_path: str, max_rows: int = 30) -> str:
    """
    Reads a sample of a data file from a Unity Catalog volume using PySpark
    on serverless compute. Spark native readers handle CSV, JSON, Parquet,
    ORC, and Avro with full schema inference.

    Args:
        file_path (str): Full path to the file inside a Unity Catalog volume.
            Example: /Volumes/main/raw/landing/customers.csv
        max_rows (int): Maximum number of sample rows to return. Defaults to 30.

    Returns:
        str: JSON string with columns, schema_info, sample_rows.
    """
    import json
    from databricks.connect import DatabricksSession

    try:
        spark = DatabricksSession.builder.serverless(True).getOrCreate()
        file_ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""

        result = {
            "file_path": file_path, "file_type": file_ext,
            "columns": [], "sample_rows": [], "row_count_sample": 0,
            "schema_info": {}, "total_columns": 0,
        }

        if file_ext in ("csv", "tsv", "txt"):
            sep = "\t" if file_ext == "tsv" else ","
            df = spark.read.format("csv").options(
                header="true", inferSchema="true", sep=sep
            ).load(file_path)
        elif file_ext == "parquet":
            df = spark.read.parquet(file_path)
        elif file_ext in ("json", "jsonl"):
            df = spark.read.format("json").option(
                "multiLine", file_ext == "json"
            ).load(file_path)
        elif file_ext == "orc":
            df = spark.read.orc(file_path)
        elif file_ext == "avro":
            df = spark.read.format("avro").load(file_path)
        else:
            df = spark.read.text(file_path)

        type_map = {
            "StringType": "STRING", "IntegerType": "INT", "LongType": "BIGINT",
            "DoubleType": "DOUBLE", "FloatType": "FLOAT", "BooleanType": "BOOLEAN",
            "DateType": "DATE", "TimestampType": "TIMESTAMP",
        }
        result["columns"] = [f.name for f in df.schema.fields]
        result["total_columns"] = len(df.schema.fields)
        result["schema_info"] = {
            f.name: type_map.get(type(f.dataType).__name__, str(f.dataType))
            for f in df.schema.fields
        }

        rows = df.limit(max_rows).toPandas()
        result["sample_rows"] = json.loads(
            rows.to_json(orient="records", default_handler=str, date_format="iso")
        )
        result["row_count_sample"] = len(result["sample_rows"])
        return json.dumps(result, default=str)

    except Exception as e:
        return json.dumps({"error": str(e), "file_path": file_path})


def _uc_get_volume_snapshot(catalog: str, schema: str, volume: str) -> str:
    """
    Scans all files in a Unity Catalog volume and returns a comprehensive
    snapshot. Uses the Databricks SDK to list files, then PySpark on
    serverless compute to read schema and sample data from every file.

    Args:
        catalog (str): Unity Catalog catalog name. Example: main
        schema (str): Schema name. Example: raw_data
        volume (str): Volume name. Example: landing_zone

    Returns:
        str: JSON string with volume info, file list, and data source samples.
    """
    import json
    from databricks.sdk import WorkspaceClient
    from databricks.connect import DatabricksSession

    volume_path = f"/Volumes/{catalog}/{schema}/{volume}"
    snapshot = {
        "volume": {"catalog": catalog, "schema": schema, "volume": volume, "path": volume_path},
        "files": [], "data_sources": [],
    }
    supported_ext = {"csv", "tsv", "json", "jsonl", "parquet", "orc", "avro", "txt"}

    try:
        w = WorkspaceClient()
        spark = DatabricksSession.builder.serverless(True).getOrCreate()

        top_files = []
        for f in w.files.list_directory_contents(directory_path=volume_path):
            top_files.append({
                "name": f.name, "path": f.path,
                "is_directory": f.is_directory,
                "file_size": f.file_size if hasattr(f, "file_size") and f.file_size else None,
            })
        snapshot["files"] = top_files

        data_file_paths = []
        for f in top_files:
            if f.get("is_directory"):
                try:
                    for sf in w.files.list_directory_contents(directory_path=f["path"]):
                        if not sf.is_directory:
                            ext = sf.name.rsplit(".", 1)[-1].lower() if "." in sf.name else ""
                            if ext in supported_ext:
                                data_file_paths.append(sf.path)
                except Exception:
                    pass
            else:
                ext = f["name"].rsplit(".", 1)[-1].lower() if "." in f["name"] else ""
                if ext in supported_ext:
                    data_file_paths.append(f["path"])

        type_map = {
            "StringType": "STRING", "IntegerType": "INT", "LongType": "BIGINT",
            "DoubleType": "DOUBLE", "FloatType": "FLOAT", "BooleanType": "BOOLEAN",
            "DateType": "DATE", "TimestampType": "TIMESTAMP",
        }

        for fpath in data_file_paths:
            try:
                ext = fpath.rsplit(".", 1)[-1].lower() if "." in fpath else ""
                if ext in ("csv", "tsv", "txt"):
                    sep = "\t" if ext == "tsv" else ","
                    df = spark.read.format("csv").options(
                        header="true", inferSchema="true", sep=sep
                    ).load(fpath)
                elif ext == "parquet":
                    df = spark.read.parquet(fpath)
                elif ext in ("json", "jsonl"):
                    df = spark.read.format("json").option("multiLine", ext == "json").load(fpath)
                elif ext == "orc":
                    df = spark.read.orc(fpath)
                elif ext == "avro":
                    df = spark.read.format("avro").load(fpath)
                else:
                    df = spark.read.text(fpath)

                sample_result = {
                    "file_path": fpath, "file_type": ext,
                    "columns": [f.name for f in df.schema.fields],
                    "total_columns": len(df.schema.fields),
                    "schema_info": {
                        f.name: type_map.get(type(f.dataType).__name__, str(f.dataType))
                        for f in df.schema.fields
                    },
                }
                rows = df.limit(20).toPandas()
                sample_result["sample_rows"] = json.loads(
                    rows.to_json(orient="records", default_handler=str, date_format="iso")
                )
                sample_result["row_count_sample"] = len(sample_result["sample_rows"])
                snapshot["data_sources"].append(sample_result)
            except Exception:
                pass

        snapshot["total_data_sources"] = len(snapshot["data_sources"])
        return json.dumps(snapshot, default=str)

    except Exception as e:
        return json.dumps({"error": str(e)})


def register_uc_tools(catalog: str = None, schema: str = None):
    """
    Register agent tool functions in Unity Catalog using the
    DatabricksFunctionClient.create_python_function API.

    The registered UC functions use PySpark via DatabricksSession
    (serverless) to read data files — no local file downloads.

    Args:
        catalog: Target catalog (defaults to TOOLS_CATALOG env var).
        schema: Target schema (defaults to TOOLS_SCHEMA env var).

    Returns:
        List of registered fully-qualified function names.
    """
    from unitycatalog.ai.core.databricks import DatabricksFunctionClient

    cat = catalog or TOOLS_CATALOG
    sch = schema or TOOLS_SCHEMA
    client = DatabricksFunctionClient()

    # Register the UC-compatible versions (self-contained, imports inside body)
    uc_functions = [
        (_uc_list_volume_files, "list_volume_files"),
        (_uc_read_file_sample, "read_file_sample"),
        (_uc_get_volume_snapshot, "get_volume_snapshot"),
    ]

    registered = []
    for func, name in uc_functions:
        # Rename the function so UC registers it with the clean name
        func.__name__ = name
        func.__qualname__ = name
        client.create_python_function(
            func=func,
            catalog=cat,
            schema=sch,
            replace=True,
        )
        fqn = f"{cat}.{sch}.{name}"
        registered.append(fqn)
        print(f"Registered: {fqn}")

    return registered


def get_tool_names(catalog: str = None, schema: str = None) -> list:
    """Return fully qualified names of all registered UC tool functions."""
    cat = catalog or TOOLS_CATALOG
    sch = schema or TOOLS_SCHEMA
    return [
        f"{cat}.{sch}.list_volume_files",
        f"{cat}.{sch}.read_file_sample",
        f"{cat}.{sch}.get_volume_snapshot",
    ]


# ═══════════════════════════════════════════════════════════════════
# REST API helpers (for Flask volume browser — lightweight SDK calls)
# ═══════════════════════════════════════════════════════════════════

def api_list_catalogs(_ws_client=None) -> dict:
    """List all catalogs in Unity Catalog (for the REST API browser)."""
    try:
        from databricks.sdk import WorkspaceClient
        w = _ws_client or WorkspaceClient()
        catalogs = []
        for cat in w.catalogs.list(include_browse=True):
            catalogs.append({
                "name": cat.name,
                "comment": cat.comment or "",
                "owner": cat.owner or "",
            })
        return {"catalogs": catalogs, "count": len(catalogs)}
    except Exception as e:
        return {"error": str(e)}


def api_list_schemas(catalog_name: str, _ws_client=None) -> dict:
    """List all schemas in a given catalog (for the REST API browser)."""
    try:
        from databricks.sdk import WorkspaceClient
        w = _ws_client or WorkspaceClient()
        schemas = []
        for s in w.schemas.list(catalog_name=catalog_name):
            schemas.append({
                "name": s.name,
                "full_name": s.full_name,
                "comment": s.comment or "",
                "owner": s.owner or "",
            })
        return {"schemas": schemas, "count": len(schemas)}
    except Exception as e:
        return {"error": str(e)}


def api_list_volumes(catalog_name: str, schema_name: str, _ws_client=None) -> dict:
    """List all volumes in a given catalog and schema (for the REST API browser)."""
    try:
        from databricks.sdk import WorkspaceClient
        w = _ws_client or WorkspaceClient()
        volumes = []
        for vol in w.volumes.list(catalog_name=catalog_name, schema_name=schema_name):
            volumes.append({
                "name": vol.name,
                "full_name": vol.full_name,
                "volume_type": vol.volume_type.value if vol.volume_type else "UNKNOWN",
                "comment": vol.comment or "",
                "storage_location": vol.storage_location or "",
            })
        return {"volumes": volumes, "count": len(volumes)}
    except Exception as e:
        return {"error": str(e)}
