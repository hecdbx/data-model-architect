"""
Flask Backend for the Data Modeling Databricks App.

Serves the React frontend and provides API endpoints for:
- Browsing Unity Catalog (catalogs, schemas, volumes, files)
- Reading file samples via PySpark on serverless compute (Databricks Connect)
- Running the AI agent to generate data models
- Serving the generated creation scripts

Data reading is powered by PySpark executing remotely on Databricks
serverless compute via Databricks Connect — no local file processing.
"""

import os
import json
import uuid
import threading
from flask import Flask, request, jsonify, send_from_directory

# In-memory job store: job_id -> {"status": "pending|running|done|error", "result": ...}
_jobs: dict = {}

from agent.tools import (
    api_list_catalogs,
    api_list_schemas,
    api_list_volumes,
    list_volume_files,
    read_file_sample,
    get_volume_snapshot,
)
from agent.agent import run_agent_with_tools, generate_pipeline_script, generate_pipeline_config, generate_pipeline_with_llm
from agent.auth import get_user_workspace_client, get_user_token

# Build folder is relative to the project root (Vite outputs to /build)
BUILD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")
app = Flask(__name__, static_folder=BUILD_DIR, static_url_path="")


# ─── Serve React App ────────────────────────────────────────────────
@app.route("/")
def serve_react():
    return send_from_directory(app.static_folder, "index.html")


@app.errorhandler(404)
def not_found(e):
    # Support React Router (client-side routing)
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found"}), 404
    return send_from_directory(app.static_folder, "index.html")


# ─── API: Unity Catalog Browsing (Databricks SDK) ──────────────────
@app.route("/api/catalogs", methods=["GET"])
def api_catalogs():
    w = get_user_workspace_client(request)
    result = api_list_catalogs(_ws_client=w)
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/api/catalogs/<catalog_name>/schemas", methods=["GET"])
def api_schemas(catalog_name):
    w = get_user_workspace_client(request)
    result = api_list_schemas(catalog_name, _ws_client=w)
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/api/catalogs/<catalog_name>/schemas/<schema_name>/volumes", methods=["GET"])
def api_volumes(catalog_name, schema_name):
    w = get_user_workspace_client(request)
    result = api_list_volumes(catalog_name, schema_name, _ws_client=w)
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/api/files", methods=["GET"])
def api_list_files():
    """List files in a volume directory (Databricks SDK)."""
    volume_path = request.args.get("path")
    if not volume_path:
        return jsonify({"error": "Missing 'path' parameter"}), 400
    w = get_user_workspace_client(request)
    result_str = list_volume_files(volume_path, _ws_client=w)
    result = json.loads(result_str) if isinstance(result_str, str) else result_str
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


# ─── API: File Reading (PySpark on serverless compute) ──────────────
@app.route("/api/file-sample", methods=["GET"])
def api_file_sample():
    """
    Read a sample of a data file using PySpark on Databricks serverless
    compute. Spark handles CSV, JSON, Parquet, ORC, Avro with schema
    inference — no local file downloads needed.
    """
    file_path = request.args.get("path")
    if not file_path:
        return jsonify({"error": "Missing 'path' parameter"}), 400
    max_rows = request.args.get("max_rows", 50, type=int)
    result_str = read_file_sample(file_path, max_rows=max_rows)
    result = json.loads(result_str) if isinstance(result_str, str) else result_str
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/api/volume-snapshot", methods=["GET"])
def api_volume_snapshot():
    """
    Scan an entire volume: list files (SDK) then read schema + sample
    data from every supported file using PySpark on serverless compute.
    """
    catalog = request.args.get("catalog")
    schema = request.args.get("schema")
    volume = request.args.get("volume")
    if not all([catalog, schema, volume]):
        return jsonify({"error": "Missing catalog, schema, or volume parameter"}), 400
    w = get_user_workspace_client(request)
    result_str = get_volume_snapshot(catalog, schema, volume, _ws_client=w)
    result = json.loads(result_str) if isinstance(result_str, str) else result_str
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


# ─── API: Generate Data Model (AI Agent + PySpark) ──────────────────
@app.route("/api/generate-model", methods=["POST"])
def api_generate_model():
    """
    Start async data model generation. Returns a job_id immediately.
    Poll /api/job/<job_id> for status and result.
    """
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body is required"}), 400

    catalog = data.get("catalog")
    schema = data.get("schema")
    volume = data.get("volume")
    model_type = data.get("model_type", "medallion")

    if not all([catalog, schema, volume]):
        return jsonify({"error": "Missing catalog, schema, or volume"}), 400

    if model_type not in ("medallion", "star_schema", "data_vault"):
        return jsonify({
            "error": "Invalid model_type. Must be one of: medallion, star_schema, data_vault"
        }), 400

    user_token = get_user_token(request)
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "running"}

    def _run():
        try:
            result = run_agent_with_tools(catalog, schema, volume, model_type, user_token=user_token)
            if "error" in result:
                _jobs[job_id] = {"status": "error", "error": result["error"]}
            else:
                _jobs[job_id] = {"status": "done", "model": result["model"]}
        except Exception as e:
            _jobs[job_id] = {"status": "error", "error": str(e)}

    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/job/<job_id>", methods=["GET"])
def api_job_status(job_id):
    """Poll for async generation result."""
    job = _jobs.get(job_id)
    if job is None:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


# ─── API: Register UC Tools (optional — for UC tool mode) ──────────
@app.route("/api/register-tools", methods=["POST"])
def api_register_tools():
    """
    Register the agent tool functions in Unity Catalog.
    Only needed if using TOOL_MODE=uc. Call once during setup.

    Optional request body:
    {
        "catalog": "my_catalog",
        "schema": "my_schema"
    }
    """
    from agent.tools import register_uc_tools

    data = request.get_json() or {}
    catalog = data.get("catalog")
    schema = data.get("schema")

    try:
        registered = register_uc_tools(catalog=catalog, schema=schema)
        return jsonify({
            "success": True,
            "registered_functions": registered,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ─── API: Generate SDP Pipeline ──────────────────────────────────────
@app.route("/api/generate-pipeline", methods=["POST"])
def api_generate_pipeline():
    """
    Generate a Spark Declarative Pipeline (SDP) script from a data model
    using Claude Opus with SDP skill documentation as context.
    Returns a job_id for async polling.
    """
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body is required"}), 400

    model = data.get("model")
    catalog = data.get("catalog")
    schema = data.get("schema")
    volume = data.get("volume")

    if not model or not catalog or not schema or not volume:
        return jsonify({"error": "Missing model, catalog, schema, or volume"}), 400

    user_token = get_user_token(request)
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "running"}

    def _run():
        try:
            result = generate_pipeline_with_llm(model, catalog, schema, volume, user_token=user_token)
            if "error" in result:
                _jobs[job_id] = {"status": "error", "error": result["error"]}
            else:
                _jobs[job_id] = {
                    "status": "done",
                    "pipeline_script": result["pipeline_script"],
                    "pipeline_config": result["pipeline_config"],
                }
        except Exception as e:
            _jobs[job_id] = {"status": "error", "error": str(e)}

    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/deploy-pipeline", methods=["POST"])
def api_deploy_pipeline():
    """
    Deploy an SDP pipeline to the Databricks workspace.
    Creates the pipeline via the Databricks SDK Pipelines API.
    """
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body is required"}), 400

    pipeline_script = data.get("pipeline_script")
    catalog = data.get("catalog")
    schema = data.get("schema")
    volume = data.get("volume")
    pipeline_name = data.get("pipeline_name")
    model_type = data.get("model_type", "medallion")

    if not pipeline_script or not catalog or not schema:
        return jsonify({"error": "Missing pipeline_script, catalog, or schema"}), 400

    user_ws_client = get_user_workspace_client(request)
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "running"}

    def _deploy():
        try:
            from databricks.sdk.service.pipelines import (
                PipelineLibrary,
                NotebookLibrary,
            )
            from databricks.sdk.service.workspace import ImportFormat, Language
            import base64

            w = user_ws_client
            name = pipeline_name or f"{schema}_{model_type}_pipeline"

            # Upload the pipeline script to workspace
            workspace_path = f"/Workspace/Users/{w.current_user.me().user_name}/sdp_pipelines/{name}"
            script_path = f"{workspace_path}/pipeline.py"

            # Create the directory
            try:
                w.workspace.mkdirs(workspace_path)
            except Exception:
                pass  # Directory may already exist

            # Upload the pipeline Python file
            script_bytes = pipeline_script.encode("utf-8")
            w.workspace.import_(
                path=script_path,
                content=base64.b64encode(script_bytes).decode("utf-8"),
                format=ImportFormat.SOURCE,
                language=Language.PYTHON,
                overwrite=True,
            )

            # Ensure the metadata volume exists for Auto Loader schema location
            metadata_volume = f"{volume}_metadata"
            try:
                w.volumes.read(f"{catalog}.{schema}.{metadata_volume}")
            except Exception:
                try:
                    from databricks.sdk.service.catalog import VolumeType
                    w.volumes.create(
                        catalog_name=catalog,
                        schema_name=schema,
                        name=metadata_volume,
                        volume_type=VolumeType.MANAGED,
                        comment="Auto Loader schema metadata for SDP pipeline",
                    )
                except Exception:
                    pass  # May lack permissions; pipeline will still work if volume exists

            # Check if a pipeline with this name already exists
            existing_id = None
            for p in w.pipelines.list_pipelines(filter=f"name LIKE '{name}'"):
                if p.name == name:
                    existing_id = p.pipeline_id
                    break

            pipeline_libs = [
                PipelineLibrary(
                    notebook=NotebookLibrary(path=script_path)
                )
            ]
            pipeline_config = {
                "target_catalog": catalog,
                "target_schema": schema,
                "source_volume_path": f"/Volumes/{catalog}/{schema}/{volume}",
                "schema_location_base": f"/Volumes/{catalog}/{schema}/{volume}_metadata/schemas",
            }

            if existing_id:
                # Update the existing pipeline
                w.pipelines.update(
                    pipeline_id=existing_id,
                    name=name,
                    catalog=catalog,
                    target=schema,
                    serverless=True,
                    development=True,
                    channel="PREVIEW",
                    continuous=False,
                    libraries=pipeline_libs,
                    configuration=pipeline_config,
                )
                result_pipeline_id = existing_id
            else:
                # Create a new pipeline
                pipeline = w.pipelines.create(
                    name=name,
                    catalog=catalog,
                    target=schema,
                    serverless=True,
                    development=True,
                    channel="PREVIEW",
                    continuous=False,
                    libraries=pipeline_libs,
                    configuration=pipeline_config,
                )
                result_pipeline_id = pipeline.pipeline_id

            _jobs[job_id] = {
                "status": "done",
                "pipeline_id": result_pipeline_id,
                "pipeline_name": name,
                "script_path": script_path,
            }
        except Exception as e:
            _jobs[job_id] = {"status": "error", "error": str(e)}

    threading.Thread(target=_deploy, daemon=True).start()
    return jsonify({"job_id": job_id})


# ─── API: Saved Models (Lakebase) ────────────────────────────────────
@app.route("/api/models", methods=["GET"])
def api_list_models():
    """List saved models, optionally filtered by catalog/schema."""
    from agent.db import get_lakebase_client
    try:
        db = get_lakebase_client()
        models = db.list_models(
            catalog=request.args.get("catalog"),
            schema_name=request.args.get("schema"),
        )
        return jsonify({"models": models})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/models/<model_id>", methods=["GET"])
def api_get_model(model_id):
    """Get a specific saved model by ID."""
    from agent.db import get_lakebase_client
    try:
        db = get_lakebase_client()
        model = db.get_model(model_id)
        if model is None:
            return jsonify({"error": "Model not found"}), 404
        return jsonify(model)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/models", methods=["POST"])
def api_save_model():
    """Save a generated data model to Lakebase."""
    from agent.db import get_lakebase_client
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    name = data.get("name")
    model_json = data.get("model")
    catalog = data.get("catalog")
    schema = data.get("schema")
    volume = data.get("volume")

    if not all([name, model_json, catalog, schema, volume]):
        return jsonify({"error": "Missing required fields"}), 400

    try:
        db = get_lakebase_client()
        result = db.save_model(
            name=name,
            model_json=model_json,
            model_type=model_json.get("model_type", "unknown"),
            catalog=catalog,
            schema_name=schema,
            volume=volume,
            description=model_json.get("description"),
            created_by=data.get("created_by"),
        )
        return jsonify(result), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/models/<model_id>", methods=["DELETE"])
def api_delete_model(model_id):
    """Delete a saved model."""
    from agent.db import get_lakebase_client
    try:
        db = get_lakebase_client()
        deleted = db.delete_model(model_id)
        if not deleted:
            return jsonify({"error": "Model not found"}), 404
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/models/<model_id>/pipeline", methods=["PUT"])
def api_update_model_pipeline(model_id):
    """Update the pipeline script/config for a saved model."""
    from agent.db import get_lakebase_client
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400
    try:
        db = get_lakebase_client()
        db.update_pipeline(
            model_id=model_id,
            pipeline_script=data.get("pipeline_script"),
            pipeline_config=data.get("pipeline_config"),
        )
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ─── Health Check ───────────────────────────────────────────────────
@app.route("/api/health", methods=["GET"])
def health():
    """
    Health check endpoint. Also verifies Databricks Connect
    (serverless) and SDK connectivity.
    """
    status = {
        "status": "healthy",
        "service": "data-model-architect",
        "version": "2.0.0",
        "llm_endpoint": os.environ.get("SERVING_ENDPOINT", "databricks-claude-opus-4-6"),
        "tool_mode": os.environ.get("TOOL_MODE", "direct"),
        "spark_connected": False,
        "sdk_connected": False,
    }

    # Test Databricks SDK connectivity
    try:
        from databricks.sdk import WorkspaceClient
        w = WorkspaceClient()
        w.current_user.me()
        status["sdk_connected"] = True
    except Exception as e:
        status["sdk_error"] = str(e)

    # Test Databricks Connect (serverless Spark)
    try:
        from agent.spark_client import get_spark
        spark = get_spark()
        # Simple test: run a trivial Spark SQL
        spark.sql("SELECT 1 AS test").collect()
        status["spark_connected"] = True
    except Exception as e:
        status["spark_error"] = str(e)

    return jsonify(status)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
