from flask import Blueprint, current_app, jsonify, render_template, request

from app.services.investigation import investigate
from app.services.errors import IntegrationError
from app.services.provider import provider_status, check_provider
from app.services.storage import load_investigation
from app.services.medical_scope import is_medical_research_question

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    return render_template("index.html")


@main_bp.post("/api/investigate")
def investigate_route():
    payload = request.get_json(silent=True) or {}
    research_idea = payload.get("research_idea", "")

    if not isinstance(research_idea, str) or not research_idea.strip():
        return jsonify({"error": "Please enter a research question or hypothesis."}), 400

    if not is_medical_research_question(research_idea):
        return jsonify({
            "error": "ScholarAI investigates medical and biomedical research only. Please enter a hypothesis related to human health, disease, clinical care, public health, or biomedical science.",
            "code": "NON_MEDICAL_HYPOTHESIS",
        }), 422

    if len(research_idea.strip()) > 4000:
        return jsonify({"error": "Your research idea is too long. Please keep it under 4,000 characters."}), 400

    try:
        result = investigate(research_idea.strip(), current_app.config)
        return jsonify(result)
    except IntegrationError as exc:
        current_app.logger.warning("Investigation integration error [%s]: %s", exc.code, exc.message)
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.exception("Unexpected investigation failure")
        return jsonify({
            "error": "The investigation could not be completed because of an unexpected server error.",
            "code": "INTERNAL_ERROR",
        }), 500


@main_bp.get("/api/investigate/<investigation_id>")
def retrieve_investigation(investigation_id):
    report = load_investigation(
        current_app.config.get("DATABASE_PATH", ""),
        investigation_id,
    )
    if report is None:
        return jsonify({
            "error": "Investigation not found.",
            "code": "INVESTIGATION_NOT_FOUND",
        }), 404
    return jsonify(report)


@main_bp.get("/api/providers")
def providers_route():
    status = provider_status(current_app.config)
    availability = check_provider(current_app.config)
    return jsonify({
        "status": status,
        "availability": availability,
    })

@main_bp.post("/api/proposal")
def proposal_route():
    from app.services.proposal import generate_proposal, generate_intelligence_report
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("report"), dict):
        return jsonify({"error": "An investigation report is required."}), 400
    try:
        return jsonify((generate_intelligence_report if payload.get("mode") == "hypothesis" else generate_proposal)(payload["report"], current_app.config))
    except IntegrationError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.exception("Proposal generation failed")
        return jsonify({"error": "Proposal generation failed.", "code": "PROPOSAL_ERROR"}), 500


@main_bp.post("/api/research-tools")
def research_tools_route():
    from app.services.research_tools import generate_tool
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return jsonify({"error": "A research tool action is required."}), 400
    try:
        return jsonify(generate_tool(payload["action"], payload.get("report"),
                                     current_app.config, payload.get("gap")))
    except IntegrationError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.exception("Research tool failed")
        return jsonify({"error": "Research tool failed.", "code": "TOOL_ERROR"}), 500
