import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

PARAM_TOKEN = "uptown_lead_intake.token"
SPAM_STAGE_NAME = "Spam"


class UptownLeadIntake(http.Controller):

    def _spam_stage(self, env):
        """Folded stage parked at the end of the pipeline, created once."""
        Stage = env["crm.stage"].sudo()
        stage = Stage.search([("name", "=", SPAM_STAGE_NAME)], limit=1)
        if not stage:
            stage = Stage.create({
                "name": SPAM_STAGE_NAME,
                "sequence": 99,
                "fold": True,
            })
        return stage

    def _token_ok(self):
        expected = request.env["ir.config_parameter"].sudo().get_param(PARAM_TOKEN) or ""
        supplied = request.httprequest.headers.get("X-UF-Token") or ""
        if not expected:
            _logger.warning("uptown_lead_intake: no token configured; rejecting request")
            return False
        return supplied and len(expected) > 20 and supplied == expected

    @http.route("/uptownfixit/lead", type="http", auth="public", methods=["POST"], csrf=False)
    def intake(self, **kwargs):
        if not self._token_ok():
            return request.make_response(
                json.dumps({"ok": False, "error": "unauthorized"}),
                headers=[("Content-Type", "application/json")],
                status=401,
            )

        payload = request.httprequest.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        email = (payload.get("email") or "").strip()
        phone = (payload.get("phone") or "").strip()

        if not name or not (email or phone):
            return request.make_response(
                json.dumps({"ok": False, "error": "missing name or contact"}),
                headers=[("Content-Type", "application/json")],
                status=400,
            )

        address = (payload.get("address") or "").strip()
        message = (payload.get("message") or "").strip()
        service_type = (payload.get("service_type") or "").strip()
        source_url = (payload.get("source_url") or "").strip()
        referrer = (payload.get("referrer") or "").strip()
        wp_lead_id = payload.get("lead_id")
        is_spam = bool(payload.get("spam"))
        spam_score = payload.get("spam_score") or 0
        spam_reasons = (payload.get("spam_reasons") or "").strip()

        description_lines = []
        if is_spam:
            description_lines.append(
                "SPAM SCORE %s — %s" % (spam_score, spam_reasons or "flagged by WordPress")
            )
            description_lines.append("")
        if service_type:
            description_lines.append("Service type: %s" % service_type)
        description_lines.append("Address / neighborhood: %s" % (address or "(not given)"))
        description_lines.append("")
        description_lines.append(message or "(no description given)")
        if source_url:
            description_lines.append("")
            description_lines.append("Came from: %s" % source_url)
        if referrer:
            description_lines.append("Referrer: %s" % referrer)
        if wp_lead_id:
            description_lines.append("WordPress lead #%s" % wp_lead_id)

        Source = request.env["utm.source"].sudo()
        source = Source.search([("name", "=", "Website")], limit=1) or Source.create({"name": "Website"})

        vals = {
            "name": "%s — %s" % (name, address or "small job"),
            "contact_name": name,
            "email_from": email or False,
            "phone": phone or False,
            "street": address or False,
            "description": "\n".join(description_lines),
            "type": "lead",
            "source_id": source.id,
        }

        if is_spam:
            vals["stage_id"] = self._spam_stage(request.env).id

        try:
            lead = request.env["crm.lead"].sudo().create(vals)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("uptown_lead_intake: create failed")
            return request.make_response(
                json.dumps({"ok": False, "error": str(exc)[:200]}),
                headers=[("Content-Type", "application/json")],
                status=500,
            )

        _logger.info("uptown_lead_intake: created crm.lead %s from WP lead %s", lead.id, wp_lead_id)
        return request.make_response(
            json.dumps({"ok": True, "lead_id": lead.id}),
            headers=[("Content-Type", "application/json")],
            status=200,
        )
