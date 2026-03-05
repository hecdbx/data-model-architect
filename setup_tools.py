# Databricks notebook source
# MAGIC %md
# MAGIC # Data Model Architect - Setup UC Tool Functions
# MAGIC
# MAGIC Run this notebook **once** to register the AI agent tool functions
# MAGIC in Unity Catalog. These functions use:
# MAGIC - **Databricks SDK** to list files in Unity Catalog volumes
# MAGIC - **PySpark on serverless compute** (via DatabricksSession) to read data samples
# MAGIC
# MAGIC **Prerequisites:**
# MAGIC - Databricks Runtime 15.0+
# MAGIC - Serverless compute enabled
# MAGIC - `CREATE FUNCTION` privilege on the target schema

# COMMAND ----------

# MAGIC %pip install unitycatalog-ai[databricks] unitycatalog-langchain[databricks] databricks-langchain databricks-connect
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# Configuration: Set your catalog and schema for tool registration
CATALOG = "main"               # Change to your catalog
SCHEMA = "data_model_agent"    # Change to your schema

# Create the schema if it doesn't exist
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")

# COMMAND ----------

from unitycatalog.ai.core.databricks import DatabricksFunctionClient

client = DatabricksFunctionClient()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tool 1: list_volume_files
# MAGIC Lists all files and directories in a Unity Catalog volume path using the Databricks SDK.

# COMMAND ----------

def list_volume_files(volume_path: str) -> str:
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


info = client.create_python_function(
    func=list_volume_files,
    catalog=CATALOG,
    schema=SCHEMA,
    replace=True,
)
print(f"Registered: {CATALOG}.{SCHEMA}.list_volume_files")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tool 2: read_file_sample (PySpark on serverless compute)
# MAGIC Reads a sample of a data file by executing PySpark on Databricks serverless
# MAGIC compute via Databricks Connect. Spark handles schema inference natively.

# COMMAND ----------

def read_file_sample(file_path: str, max_rows: int = 30) -> str:
    """
    Reads a sample of a data file from a Unity Catalog volume by executing
    PySpark on Databricks serverless compute via Databricks Connect.
    Spark native readers handle CSV, JSON, Parquet, ORC, and Avro with
    full schema inference. No local file downloads needed.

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

        # Read the file using the appropriate Spark reader
        if file_ext in ("csv", "tsv", "txt"):
            sep = "\t" if file_ext == "tsv" else ","
            df = spark.read.format("csv").options(
                header="true", inferSchema="true", sep=sep,
                multiLine="true", escape='"',
            ).load(file_path)
        elif file_ext == "parquet":
            df = spark.read.parquet(file_path)
        elif file_ext in ("json", "jsonl"):
            df = spark.read.format("json").options(
                multiLine=(file_ext == "json"), inferSchema="true",
            ).load(file_path)
        elif file_ext == "orc":
            df = spark.read.orc(file_path)
        elif file_ext == "avro":
            df = spark.read.format("avro").load(file_path)
        else:
            df = spark.read.text(file_path)

        # Extract schema with Spark SQL type names
        type_map = {
            "StringType": "STRING", "IntegerType": "INT", "LongType": "BIGINT",
            "ShortType": "SMALLINT", "ByteType": "TINYINT",
            "DoubleType": "DOUBLE", "FloatType": "FLOAT", "BooleanType": "BOOLEAN",
            "DateType": "DATE", "TimestampType": "TIMESTAMP", "BinaryType": "BINARY",
        }
        result["columns"] = [f.name for f in df.schema.fields]
        result["total_columns"] = len(df.schema.fields)
        result["schema_info"] = {
            f.name: type_map.get(type(f.dataType).__name__, str(f.dataType))
            for f in df.schema.fields
        }

        # Get sample rows (executed on serverless compute)
        rows = df.limit(max_rows).toPandas()
        result["sample_rows"] = json.loads(
            rows.to_json(orient="records", default_handler=str, date_format="iso")
        )
        result["row_count_sample"] = len(result["sample_rows"])
        return json.dumps(result, default=str)

    except Exception as e:
        return json.dumps({"error": str(e), "file_path": file_path})


info = client.create_python_function(
    func=read_file_sample,
    catalog=CATALOG,
    schema=SCHEMA,
    replace=True,
)
print(f"Registered: {CATALOG}.{SCHEMA}.read_file_sample")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tool 3: get_volume_snapshot (SDK listing + PySpark reading)
# MAGIC Scans an entire volume: lists files via SDK, reads data via PySpark on serverless.

# COMMAND ----------

def get_volume_snapshot(catalog: str, schema: str, volume: str) -> str:
    """
    Scans all files in a Unity Catalog volume and returns a comprehensive
    snapshot. Uses the Databricks SDK to list files, then PySpark on
    serverless compute (via Databricks Connect) to read schema and sample
    data from every supported data file.

    Args:
        catalog (str): The name of the Unity Catalog catalog. Example: main
        schema (str): The name of the schema. Example: raw_data
        volume (str): The name of the volume. Example: landing_zone

    Returns:
        str: A JSON string with volume info, file list, and data source samples.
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

        # List top-level files via SDK
        top_files = []
        for f in w.files.list_directory_contents(directory_path=volume_path):
            top_files.append({
                "name": f.name, "path": f.path,
                "is_directory": f.is_directory,
                "file_size": f.file_size if hasattr(f, "file_size") and f.file_size else None,
            })
        snapshot["files"] = top_files

        # Collect data file paths (one level of recursion)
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

        # Read samples via PySpark on serverless compute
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


info = client.create_python_function(
    func=get_volume_snapshot,
    catalog=CATALOG,
    schema=SCHEMA,
    replace=True,
)
print(f"Registered: {CATALOG}.{SCHEMA}.get_volume_snapshot")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Verify Registration

# COMMAND ----------

# Test: list_volume_files
result = client.execute_function(
    function_name=f"{CATALOG}.{SCHEMA}.list_volume_files",
    parameters={"volume_path": "/Volumes/main/default/my_volume"}  # Change to a real path
)
print("list_volume_files result:", result.value[:500] if result.value else "No result")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Wrap tools for agent usage

# COMMAND ----------

from databricks_langchain import UCFunctionToolkit

func_names = [
    f"{CATALOG}.{SCHEMA}.list_volume_files",
    f"{CATALOG}.{SCHEMA}.read_file_sample",
    f"{CATALOG}.{SCHEMA}.get_volume_snapshot",
]

toolkit = UCFunctionToolkit(function_names=func_names)
tools = toolkit.tools

print(f"Loaded {len(tools)} tools:")
for t in tools:
    print(f"  - {t.name}: {t.description[:80]}...")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Test PySpark on Serverless Compute (Direct Mode)
# MAGIC
# MAGIC This tests the direct PySpark approach using Databricks Connect.
# MAGIC This is the default mode for the app (no UC function registration needed).

# COMMAND ----------

from databricks.connect import DatabricksSession

spark_remote = DatabricksSession.builder.serverless(True).getOrCreate()

# Test: read a CSV file via PySpark on serverless
test_path = "/Volumes/main/default/my_volume/sample.csv"  # Change to a real path

try:
    df = spark_remote.read.format("csv").options(
        header="true", inferSchema="true"
    ).load(test_path)
    
    print(f"Schema ({len(df.schema.fields)} columns):")
    df.printSchema()
    
    print(f"\nSample rows:")
    df.show(5, truncate=False)
except Exception as e:
    print(f"Test skipped (update test_path): {e}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Test the Full Agent

# COMMAND ----------

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain.prompts import ChatPromptTemplate
from databricks_langchain import ChatDatabricks
import mlflow

LLM_ENDPOINT = "databricks-claude-4.6-opus"  # Change to your endpoint
llm = ChatDatabricks(endpoint=LLM_ENDPOINT, temperature=0.1, max_tokens=16000)

prompt = ChatPromptTemplate.from_messages([
    ("system", "You are a helpful data architect assistant. Use your tools to explore data."),
    ("placeholder", "{chat_history}"),
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}"),
])

mlflow.langchain.autolog()

agent = create_tool_calling_agent(llm, tools, prompt)
agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)

# Quick test: list files in a volume
result = agent_executor.invoke({
    "input": "List all files in /Volumes/main/default/my_volume",  # Change to real path
    "chat_history": [],
})
print(result["output"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Done!
# MAGIC
# MAGIC The UC functions are now registered and use PySpark on serverless compute
# MAGIC for data reading. You can deploy the Data Model Architect app.
# MAGIC
# MAGIC **Two modes are supported:**
# MAGIC
# MAGIC ### 1. Direct Mode (default — recommended)
# MAGIC No UC function registration needed. The app connects to serverless
# MAGIC compute via Databricks Connect and runs PySpark directly.
# MAGIC ```
# MAGIC TOOL_MODE=direct  (or omit — it's the default)
# MAGIC ```
# MAGIC
# MAGIC ### 2. UC Function Mode
# MAGIC Uses the UC functions registered by this notebook (via UCFunctionToolkit).
# MAGIC ```
# MAGIC TOOL_MODE=uc
# MAGIC ```
# MAGIC
# MAGIC **Environment variables for the app:**
# MAGIC - `DATABRICKS_HOST` = workspace URL
# MAGIC - `DATABRICKS_TOKEN` = personal access token
# MAGIC - `SERVING_ENDPOINT` = LLM endpoint (default: `databricks-claude-4.6-opus`)
# MAGIC - `TOOL_MODE` = `direct` or `uc` (default: `direct`)
# MAGIC - `TOOLS_CATALOG` = catalog for UC tools (UC mode only, default: `main`)
# MAGIC - `TOOLS_SCHEMA` = schema for UC tools (UC mode only, default: `data_model_agent`)
