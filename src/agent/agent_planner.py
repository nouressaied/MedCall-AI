"""WP6 - un planificateur conversationnel, tous parcours patients.

Il suggère l'étape suivante; aucun droit SQLite. Le validateur contrôle
les outils et les transitions, et les services métiers restent souverains.
Budget: au maximum une tentative Ollama par tour (échecs inclus).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import re
import urllib.request
import unicodedata
from typing import Callable
from src.agent.llm_budget import guarded_urlopen

URL = "http://127.0.0.1:11434/api/chat"

# Actions possibles, contrôlées par l'état réel et non par le modèle.
_BOOKING_ACTIONS = {
    "IDLE": {"IDENTIFY_EXAM", "ASK_EXAM_DETAILS"},
    "EXAM_TO_CONFIRM": {"ASK_EXAM_CONFIRMATION"},
    "EXAM_CONFIRMED": {"SEARCH_SLOTS", "UPDATE_PREFERENCES", "ASK_DATE_PREFERENCE", "ASK_SLOT_SELECTION"},
    "SLOT_SELECTED": {"ASK_PATIENT_NAME", "UPDATE_PREFERENCES"},
    "AWAITING_CONFIRMATION": {"REQUEST_FINAL_CONFIRMATION", "UPDATE_PREFERENCES"},
    "CONFIRMED": {"REPORT_RESULT"},
}
_ROUTE_ACTIONS = {
    "NEW_APPOINTMENT": {"IDENTIFY_EXAM", "ASK_EXAM_DETAILS", "SEARCH_SLOTS"},
    "EXISTING_APPOINTMENT": {"GET_APPOINTMENT", "REQUEST_CANCEL", "REQUEST_RESCHEDULE", "REQUEST_HUMAN"},
    "GENERAL_INFORMATION": {"QUERY_RAG", "CHECK_DOCTOR", "SEARCH_SLOTS", "IDENTIFY_EXAM"},
    "HUMAN_TRANSFER": {"REQUEST_HUMAN"},
}

@dataclass(frozen=True)
class AgentPlan:
    route: str
    action: str
    proposed_action: str | None
    valid: bool
    source: str
    llm_calls: int
    constraints_hint: dict
    model_json: dict = field(default_factory=dict)
    rejection_reason: str | None = None

    def as_dict(self):
        return {
            "route": self.route, "action": self.action,
            "proposed_action": self.proposed_action, "validated": self.valid,
            "source": self.source, "llm_calls": self.llm_calls,
            "constraints_hint": self.constraints_hint,
            "can_write_sqlite": False,
            "rejection_reason": self.rejection_reason,
        }


def _allowed(route, state):
    if route == "NEW_APPOINTMENT":
        return _BOOKING_ACTIONS.get(state, {"ASK_EXAM_DETAILS"})
    return _ROUTE_ACTIONS.get(route, {"REQUEST_HUMAN"})



# MEDCALL_SEMANTIC_VALIDATION_V1

def _semantic_normalize(text):
    text = unicodedata.normalize(
        "NFD", str(text or "").casefold()
    )
    return "".join(
        c for c in text
        if not unicodedata.combining(c)
    )


def _has_explicit_exam(text):
    t = _semantic_normalize(text)
    return bool(re.search(
        r"\b(irm|irn|mri|scanner|scaner|tdm|"
        r"radio|radiographie|echographie|echo|"
        r"mammographie|doppler|coroscanner|"
        r"uroscanner|densitometrie)\b",
        t
    ))


def _is_admin_question(text):
    t = _semantic_normalize(text)
    doctor = re.search(
        r"\b(docteur|medecin|radiologue|dr)\b", t
    )

    if doctor:
        return False

    return bool(re.search(
        r"\b(horaires? d.ouverture|"
        r"horaires? du centre|ouverture|fermeture|"
        r"carte bancaire|paiement|adresse|parking|"
        r"mutuelle|localisation|assurance)\b",
        t
    ))


def _default_action(route, state, text, slots_available=0):
    t = "".join(c for c in unicodedata.normalize("NFD", (text or "").casefold()) if not unicodedata.combining(c))
    if route == "NEW_APPOINTMENT":
        if state == "EXAM_TO_CONFIRM": return "ASK_EXAM_CONFIRMATION"
        if state == "AWAITING_CONFIRMATION": return "REQUEST_FINAL_CONFIRMATION"
        if state == "SLOT_SELECTED": return "ASK_PATIENT_NAME"
        if state == "EXAM_CONFIRMED":
            if re.search(r"\b(changer|modifier|plutot|sauf|excepte|autre|pas avant|apres|avant)\b", t):
                return "UPDATE_PREFERENCES"
            if slots_available and re.search(r"\b(premier|premiere|deuxieme|second|troisieme|[123]|creneau|horaire|me convient)\b", t):
                return "ASK_SLOT_SELECTION"
            return "SEARCH_SLOTS"
        if state == "CONFIRMED": return "REPORT_RESULT"

        if state == "IDLE":
            if not _has_explicit_exam(text):
                return "ASK_EXAM_DETAILS"

        return "IDENTIFY_EXAM"
    if route == "EXISTING_APPOINTMENT":
        if re.search(r"\b(annul|supprim)", t): return "REQUEST_CANCEL"
        if re.search(r"\b(modifi|decal|deplac|report)", t): return "REQUEST_RESCHEDULE"
        return "GET_APPOINTMENT"
    if route == "GENERAL_INFORMATION": return "QUERY_RAG"
    return "REQUEST_HUMAN"



# MEDCALL_QWEN_STRICT_V2

NULLABLE_STRING = {"type": ["string", "null"]}

def strict_schema(allowed):

    return {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": allowed
            },
            "entities": {
                "type": "object",
                "properties": {
                    "modality": {
                        "enum": [
                            "IRM", "Scanner",
                            "Radiographie", "Echographie",
                            None
                        ]
                    },
                    "anatomy": NULLABLE_STRING,
                    "laterality": {
                        "enum": [
                            "droite", "gauche",
                            "bilaterale", None
                        ]
                    },
                    "date": NULLABLE_STRING,
                    "time": NULLABLE_STRING
                },
                "additionalProperties": False
            },
            "sentiment": {
                "type": "object",
                "properties": {
                    "label": {
                        "enum": [
                            "NEUTRAL", "FRUSTRATED",
                            "UNCERTAIN", "POSITIVE",
                            "NEGATIVE", "UNKNOWN"
                        ]
                    }
                },
                "required": ["label"],
                "additionalProperties": False
            },
            "exam": {
                "type": "object",
                "properties": {
                    "name": NULLABLE_STRING
                },
                "additionalProperties": False
            },
            "response": {
                "type": "string",
                "maxLength": 160
            },
            "constraints_hint": {
                "type": "object",
                "properties": {
                    "time_of_day": NULLABLE_STRING,
                    "week_scope": NULLABLE_STRING,
                    "min_time": NULLABLE_STRING,
                    "max_time": NULLABLE_STRING,
                    "excluded_weekdays": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": [
                                "lundi", "mardi",
                                "mercredi", "jeudi",
                                "vendredi", "samedi",
                                "dimanche"
                            ]
                        }
                    }
                },
                "additionalProperties": False
            }
        },
        "required": [
            "action", "entities", "sentiment",
            "exam", "response", "constraints_hint"
        ],
        "additionalProperties": False
    }

PROMPT = (
    "Agent administratif MedCall-AI. "
    "Choisis UNE action autorisee selon le message et l'etat. "
    "IDENTIFY_EXAM si examen nomme; ASK_EXAM_DETAILS si vague. "
    "UPDATE_PREFERENCES pour changement, date ou exclusion; "
    "ASK_SLOT_SELECTION pour choix d'un creneau propose; "
    "SEARCH_SLOTS pour recherche de disponibilites. "
    "QUERY_RAG pour horaires du centre, adresse, paiement, "
    "preparation et description des examens. "
    "CHECK_DOCTOR uniquement si demande sur un medecin. "
    "REQUEST_CANCEL pour annulation; "
    "REQUEST_RESCHEDULE pour report ou modification. "
    "Ne confonds pas route et action. "
    "Extrais uniquement les faits explicites. "
    "Objets vides si aucun fait. "
    "Response: courte proposition administrative, une phrase. "
    "Aucun diagnostic, secret, examen invente, "
    "disponibilite inventee ou reservation directe. "
    "JSON compact sans texte supplementaire."
)

class CentralAgentPlanner:
    def __init__(self, model="qwen2.5:3b", timeout=60,
             transport: Callable | None = None,
             enabled=True):
        self.model, self.timeout = model, timeout
        self.transport, self.enabled = transport, enabled

    def _invoke(self, payload):
        if self.transport:
            return self.transport(payload)
        req = urllib.request.Request(URL, data=json.dumps(payload, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with guarded_urlopen("WP6_CENTRAL", req, timeout=self.timeout) as response:
            raw = json.load(response)["message"]["content"]
        return json.loads(raw)

    def plan(self, message, route, *, booking_state="IDLE", llm_used=0,
             call_llm=True, slots_available=0, days_available=0):
        """Un essai LLM max, jamais de données patient dans les logs/JSON retournés.

        Contraintes produites par Llama = indices UNIQUEMENT : la source de vérité
        reste CalendarPreferences et les slots SQLite vérifiés.
        """
        allowed = _allowed(route, booking_state)
        default = _default_action(route, booking_state, message, slots_available=slots_available)
        if default not in allowed:
            default = sorted(allowed)[0]
        if llm_used or not call_llm or not self.enabled:
            return AgentPlan(route, default, None, True, "SAFE_RULE", 0, {})
        # Pas de LLM pour les confirmations finales, le nom du patient, les
        # graphies WP4 nécessitant potentiellement le secours Ollama, ou les
        # suites très simples d'un oui/non. Cela protège le budget partagé.
        if (booking_state in {"AWAITING_CONFIRMATION", "SLOT_SELECTED", "EXAM_TO_CONFIRM"}
                or re.search(r"\b(?:irn\b|[eé]chographi)", message, flags=re.I)):
            return AgentPlan(route, default, None, True, "SAFE_RULE_BUDGET", 0, {})
        
        # MEDCALL_BOOKING_FAST_PATH_V5
        # Une modalité explicite autorise seulement le lancement du matching.
        # Le dialogue métier conserve les clarifications et confirmations.
        if (
            os.getenv("MEDCALL_BOOKING_FAST_PATH", "0") == "1"
            and route == "NEW_APPOINTMENT"
            and booking_state == "IDLE"
            and default == "IDENTIFY_EXAM"
            and _has_explicit_exam(message)
        ):
            return AgentPlan(
                route, default, None, True,
                "SAFE_RULE_FAST_PATH", 0, {}
            )

        if os.getenv("MEDCALL_BOOKING_FAST_PATH", "0") == "1" and route == "NEW_APPOINTMENT":
            from src.agent.conversation_v3 import simple_calendar_reply
            from src.agent.confirmation import normaliser
            if (booking_state == "EXAM_CONFIRMED" and simple_calendar_reply(message, slots_available, days_available)) or (
                booking_state == "IDLE" and re.fullmatch(r"(?:bonjour )?je (?:voudrais|veux|souhaite) prendre (?:un |le )?rendez vous", normaliser(message))):
                return AgentPlan(route, default, None, True, "SAFE_RULE_FAST_PATH", 0, {})
        calls = 1
        proposed, hints, model_json = None, {}, {}
        rejection_reason = "INVALID_OR_MISSING_ACTION"
        try:
            payload = {
                "model": self.model, "stream": False, "format": "json",
                "options": {"temperature": 0, "num_predict": 180},
                "messages": [
                    {"role": "system", "content": (
                        "Tu es l'agent central MedCall-AI. Choisis UNE prochaine action parmi "
                        "la liste autorisée. Retourne JSON avec action, entities, sentiment, exam, "
                        "response, constraints_hint. Ces champs sont des PROPOSITIONS non validées. "
                        "Les contraintes sont seulement indicatives: tu n'as PAS le droit "
                        "d'inventer des disponibilités, un examen, une identité ou une validation. "
                        "Tu n'effectues jamais de réservation, modification ou annulation. "
                        "Réponds uniquement en JSON. Ne demande aucun secret."
                    )},
                    {"role": "user", "content": json.dumps({
                        "route": route, "booking_state": booking_state,
                        "slots_proposed_count": min(int(slots_available or 0), 10),
                        "allowed_actions": sorted(allowed),
                        "message": message[:350],
                    }, ensure_ascii=False)},
                ],
            }
            if self.model == "qwen2.5:3b":
                payload["messages"][0]["content"] = PROMPT
                payload["format"] = strict_schema(sorted(allowed))
                payload["keep_alive"] = "30m"
                payload["options"] = {
                    "temperature": 0,
                    "num_ctx": 4096,
                    "num_predict": 180
                }

            response = self._invoke(payload)
            if isinstance(response, dict):
                proposed = response.get("action")
                rejection_reason = "ACTION_NOT_ALLOWED_FOR_STATE"
                model_json = {
                    "entities": response.get("entities") if isinstance(response.get("entities"), dict) else {},
                    "sentiment": response.get("sentiment") if isinstance(response.get("sentiment"), dict) else {},
                    "exam": response.get("exam") if isinstance(response.get("exam"), dict) else {},
                    "response": response.get("response") if isinstance(response.get("response"), str) else None,
                }
                if isinstance(response.get("constraints_hint"), dict):
                    # ne pas relayer données sensibles / arbitraires
                    hints = {k: response["constraints_hint"][k]
                             for k in ("time_of_day", "week_scope", "min_time", "max_time", "excluded_weekdays")
                             if k in response["constraints_hint"]}
        except (OSError, ValueError, TypeError, KeyError, TimeoutError):
            rejection_reason = "LLM_RESPONSE_OR_CONNECTION_ERROR"
        if (
            route == "GENERAL_INFORMATION"
            and proposed == "CHECK_DOCTOR"
            and _is_admin_question(message)
        ):
            return AgentPlan(
                route, "QUERY_RAG", proposed,
                True, "LLM_REALIGNED_SEMANTIC",
                calls, {}, model_json
            )

        if proposed in allowed:
            # Pour le booking, l'action doit aussi correspondre au message courant :
            # "le premier" = selection déjà fournie, pas nouvelle demande de choix.
            # La décision reste un conseil; l'exécuteur métier fait foi.
            if route == "NEW_APPOINTMENT" and proposed != default:
                return AgentPlan(route, default, proposed, True, "LLM_REALIGNED_TO_CONTEXT", calls, hints, model_json)
            # Des actions de lecture peuvent varier sans aucun effet sur SQLite.
            # Pour le booking, le dialogue validé demeure responsable de l'étape
            # exacte et ne sera JAMAIS court-circuité par une proposition LLM.
            return AgentPlan(route, proposed, proposed, True, "LLM_VALIDATED", calls, hints, model_json)
        return AgentPlan(route, default, proposed if isinstance(proposed, str) else None,
                         False, "LLM_REJECTED_FALLBACK", calls, {},
                         rejection_reason=rejection_reason)
