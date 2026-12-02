"""MedCall-AI WP6 - Agent IA orchestrateur contrôlé.

Rôle: planifier les appels d'outils à partir du routage fiable du WP3.
Le LLM n'effectue aucune mutation, n'a aucun accès SQL et ne confirme rien.
Les transactions restent entièrement confiées à BookingDialogue et aux services SQLite.

API publique:
  orchestrateur = MedCallOrchestrator()
  plan = orchestrateur.planifier(message, route_wp3, intention_detaillee)
  resultat = orchestrateur.executer(plan, question=message, session=session)

`executer` n'exécute que les outils de consultation et les retours informatifs.
Pour les parcours sensibles, retourne handled=False -> app.py original prend le relais.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
import json
import re
import unicodedata
import urllib.error
import urllib.request
from typing import Any
from src.agent.llm_budget import guarded_urlopen


OLLAMA_ENDPOINT = "http://127.0.0.1:11434/api/chat"
MODEL = "llama3.1:8b"
ROUTES = {"NEW_APPOINTMENT", "EXISTING_APPOINTMENT", "GENERAL_INFORMATION", "HUMAN_TRANSFER"}
# Tools réellement autorisés à être exécutés par ce module.
READ_ONLY_TOOLS = {"GENERAL_RAG", "EXAM_RAG", "DOCTOR_RAG", "EXAM_AVAILABILITY", "IDENTIFY_EXAM", "DOCTOR_AVAILABILITY"}
SENSITIVE = {"BOOKING_DIALOGUE", "EXISTING_APPOINTMENT_DIALOGUE", "HUMAN_TRANSFER"}


def normaliser(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").casefold())
    s = "".join(x for x in s if unicodedata.category(x) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())



# MEDCALL_ADMIN_DOCUMENT_ROUTING_V1

def demande_documents_administratifs(question):

    t = normaliser(question)

    documents = bool(re.search(
        r"\b(?:documents?|pieces|ordonnances?|"
        r"justificatifs?|carte d identite|"
        r"piece d identite|papiers)\b",
        t
    ))

    action = bool(re.search(
        r"\b(?:apporter|fournir|prevoir|"
        r"presenter|preparer|necessaires?|"
        r"requis|exiges?|obligatoires?|"
        r"quels?|quelles?|faut)\b",
        t
    ))

    return documents and action


@dataclass(frozen=True)
class Plan:
    route: str
    tool: str
    reason: str
    model_used: bool = False
    llm_proposal: str | None = None
    steps: tuple[tuple[str, str], ...] = ()  # (outil, sous-question) pour demandes composées
    llm_calls: int = 0  # nombre de requêtes HTTP Ollama effectuées par le planificateur
    decision: dict[str, Any] = field(default_factory=dict)  # JSON métier validé, aucune action SQLite

    def dict(self) -> dict[str, Any]:
        return asdict(self)


class MedCallOrchestrator:
    """Planificateur d'outils avec validation stricte du routage WP3."""

    def __init__(self, model: str = MODEL, timeout: float = 12.0, use_ollama: bool = True, doctor_handler=None):
        self.model = model
        self.timeout = timeout
        self.use_ollama = use_ollama
        self.llm_calls = 0
        self.doctor_handler = doctor_handler

    def _ollama(self, texte: str, route: str, intention: str | None) -> dict | None:
        if not self.use_ollama:
            return None
        # Unique point d'appel Ollama de ce module.
        if self.llm_calls >= 1:
            return None
        self.llm_calls += 1
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": 240},
            "messages": [
                {"role": "system", "content": (
                    "Tu es le PLANIFICATEUR d'outils de MedCall-AI, un centre d'imagerie médicale fictif. "
                    "Le routage WP3 fourni est obligatoire et prioritaire. "
                    "Tu n'es pas médecin. Tu ne proposes ni diagnostic ni examen à partir de symptômes. "
                    "Tu ne réserves, n'annules, ni ne modifies les rendez-vous. "
                    "Tu ne génères aucune donnée SQLite, date, créneau, tarif ou disponibilité. "
                    "Réponds UNIQUEMENT en JSON valide avec les clés tool, action, entities, sentiment, information_collected. "
                    "action doit être CONSULT_INFORMATION ou REQUEST_CLARIFICATION. "
                    "entities est un objet avec modality, anatomy, laterality, date, time, patient_name, "
                    "renseignés seulement si explicitement mentionnés, sinon null. "
                    "sentiment est NEUTRAL, POSITIVE, NEGATIVE ou UNKNOWN; pas de diagnostic. "
                    "information_collected est une liste des champs explicitement fournis. "
                    "Les suggestions JSON ne font jamais autorité : les règles et SQLite vérifient tout. "
                    "Outils possibles: GENERAL_RAG (horaires, lieu, administration), "
                    "EXAM_RAG (déroulement, préparation, description d'examen), "
                    "DOCTOR_RAG (informations générales sur les médecins), "
                    "DOCTOR_AVAILABILITY (horaires et disponibilité d un médecin via SQLite), "
                    "EXAM_AVAILABILITY (créneaux d'un examen, consultation uniquement), "
                    "IDENTIFY_EXAM (identifier un examen dans le catalogue), "
                    "BOOKING_DIALOGUE (nouveau rendez-vous), "
                    "EXISTING_APPOINTMENT_DIALOGUE (rendez-vous existant), "
                    "HUMAN_TRANSFER (hors périmètre ou besoin humain). "
                    "Si route_wp3 = NEW_APPOINTMENT, choisis BOOKING_DIALOGUE. "
                    "Si route_wp3 = EXISTING_APPOINTMENT, choisis EXISTING_APPOINTMENT_DIALOGUE. "
                    "Si route_wp3 = HUMAN_TRANSFER, choisis HUMAN_TRANSFER. "
                    "Pour GENERAL_INFORMATION, choisis uniquement un outil de lecture adapté."
                )},
                {"role": "user", "content": json.dumps({
                    "phrase": texte[:600], "route_wp3": route,
                    "intention_detaillee": intention,
                }, ensure_ascii=False)},
            ],
        }
        req = urllib.request.Request(
            OLLAMA_ENDPOINT,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with guarded_urlopen("WP6_ORCHESTRATOR", req, timeout=self.timeout) as response:
                content = json.load(response).get("message", {}).get("content", "")
            data = json.loads(content)
            return data if isinstance(data, dict) else None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
            return None

    @staticmethod
    def _default_tool(route: str, intention: str | None, question: str) -> str:
        if route == "NEW_APPOINTMENT":
            return "BOOKING_DIALOGUE"
        if route == "EXISTING_APPOINTMENT":
            return "EXISTING_APPOINTMENT_DIALOGUE"
        if route == "HUMAN_TRANSFER":
            return "HUMAN_TRANSFER"
        text = normaliser(question)

        if demande_documents_administratifs(question):
            return "GENERAL_RAG"

        if re.search(r"\b(docteurs?|medecins?|radiologues?|dr)\b", text):
            # MEDCALL_COMPOUND_ROUTING_FIX_V1
            if intention == "CHECK_AVAILABILITY":
                return "DOCTOR_AVAILABILITY"
            if re.search(r"\b(?:disponib\w*|libres?|occupes?|absents?)\b", text):
                return "DOCTOR_AVAILABILITY"
            return "DOCTOR_RAG"
        if intention == "CHECK_AVAILABILITY":
            return "EXAM_AVAILABILITY"
        if intention == "EXAM_INFO":
            return "EXAM_RAG"
        return "GENERAL_RAG"

    @staticmethod
    def _decision_validee(route: str, outil: str, candidat: dict | None = None) -> dict[str, Any]:
        """Schéma stable ; les extractions LLM ne sont que des INDICES non fiables.

        Le code de réservation ne doit jamais utiliser ces indices pour écrire en base.
        Le WP4 et les validateurs d'agenda restent l'autorité.
        """
        candidat = candidat if isinstance(candidat, dict) else {}
        permitted = {"modality", "anatomy", "laterality", "date", "time", "patient_name"}
        raw = candidat.get("entities")
        raw = raw if isinstance(raw, dict) else {}
        entities = {
            key: (value[:100] if isinstance(value, str) else None)
            for key in sorted(permitted)
            for value in [raw.get(key)]
        }
        sentiment = candidat.get("sentiment")
        if sentiment not in {"NEUTRAL", "POSITIVE", "NEGATIVE", "UNKNOWN"}:
            sentiment = "UNKNOWN"
        collected = candidat.get("information_collected")
        if not isinstance(collected, list):
            collected = []
        collected = [key for key in collected if isinstance(key, str) and key in permitted]
        # L'action est fixée par le code, non par le modèle.
        if route == "NEW_APPOINTMENT":
            action = "CONTINUE_BOOKING_DIALOGUE"
        elif route == "EXISTING_APPOINTMENT":
            action = "CONTINUE_EXISTING_APPOINTMENT_DIALOGUE"
        elif route == "HUMAN_TRANSFER":
            action = "REQUEST_HUMAN_TRANSFER"
        else:
            action = "CONSULT_INFORMATION"
        return {
            "route": route, "tool": outil, "action": action,
            "entities": entities, "sentiment": sentiment,
            "information_collected": collected,
            "exam_validated": False,  # seul le WP4 peut valider un ID catalogue
            "response": None,         # texte réel obtenu après exécution d'un outil
        }

    def planifier(self, message: str, route_wp3: str, intention_detaillee: str | None = None) -> Plan:
        # Compteur remis à zéro au début de chaque nouveau tour.
        self.llm_calls = 0
        if route_wp3 not in ROUTES:
            route_wp3 = "HUMAN_TRANSFER"
            tool = "HUMAN_TRANSFER"
            return Plan(route_wp3, tool, "INVALID_ROUTE",
                        decision=self._decision_validee(route_wp3, tool))
        fallback = self._default_tool(route_wp3, intention_detaillee, message)
        # Les parcours sensibles n'invoquent pas Ollama : l'état booking et les
        # transactions restent sous contrôle déterministe de BookingDialogue.
        if route_wp3 != "GENERAL_INFORMATION":
            return Plan(route_wp3, fallback, "WP3_PROTECTED_ROUTE",
                        decision=self._decision_validee(route_wp3, fallback))
        candidat = self._ollama(message, route_wp3, intention_detaillee)
        propose = candidat.get("tool") if candidat else None
        if propose not in READ_ONLY_TOOLS:
            decision = self._decision_validee(route_wp3, fallback)
            return Plan(route_wp3, fallback, "FALLBACK_RULES",
                        model_used=bool(candidat), llm_proposal=propose,
                        steps=self._planifier_etapes(message, route_wp3, intention_detaillee, fallback),
                        llm_calls=self.llm_calls, decision=decision)
        text = normaliser(message)
        if propose in {"DOCTOR_RAG", "DOCTOR_AVAILABILITY"} and not re.search(r"\b(docteurs?|medecins?|radiologues?|dr)\b", text):
            propose = fallback
        if propose == "DOCTOR_AVAILABILITY" and not re.search(
            r"\b(horaires?|planning|disponib\w*|libres?|occupes?|absents?|travaille\w*|presence)\b", text
        ):
            propose = fallback
        if propose == "EXAM_AVAILABILITY" and intention_detaillee != "CHECK_AVAILABILITY":
            propose = fallback
        if propose == "IDENTIFY_EXAM" and not re.search(
            r"\b(examen|irm|irn|scanner|radio|echographie|mammographie|doppler)\b", text
        ):
            propose = fallback
        if propose == "EXAM_RAG" and intention_detaillee not in {"EXAM_INFO", "GENERAL_INFO"}:
            propose = fallback
        return Plan(route_wp3, propose, "OLLAMA_VALIDATED", model_used=True,
                    llm_proposal=candidat.get("tool"),
                    steps=self._planifier_etapes(message, route_wp3, intention_detaillee, propose),
                    llm_calls=self.llm_calls,
                    decision=self._decision_validee(route_wp3, propose, candidat))

    @staticmethod
    def _decomposer(question: str) -> list[str]:
        """Sépare uniquement les questions manifestement multiples, sans réécrire le sens."""
        texte = (question or "").strip()
        # Ne jamais transformer un dialogue de réservation en liste d'actions.
        segments = re.split(r"(?<=[?;])\s+|\s+et\s+(?=(?:quels?|quelles?|comment|ou\s+se|est.ce\s+que|faut.il|combien|pouvez.vous|quel est|quelle est)\b)", texte, flags=re.I)
        segments = [s.strip(" ,;.?") for s in segments if s.strip(" ,;.?")]
        return segments[:3] if len(segments) > 1 else [texte]

    @staticmethod
    def _outil_lecture(phrase: str, default: str = "GENERAL_RAG") -> str:
        """Détermine un outil par sous-question ; aucune instruction d'écriture possible."""
        t = normaliser(phrase)

        if demande_documents_administratifs(phrase):
            return "GENERAL_RAG"

        if re.search(r"\b(horaires? (?:d ouverture|du centre|de la clinique)|vos horaires?|heures? d ouverture|ou se trouve votre centre|ouverture|fermeture|adresse|localisation|parking|tarifs?|paiement|carte bancaire|mutuelle)\b", t):
            return "GENERAL_RAG"
        if re.search(r"\b(docteurs?|medecins?|radiologues?|dr)\b", t):
            if re.search(r"\b(horaires?|planning|disponib\w*|libres?|occupes?|absents?|travaille\w*|presence)\b", t):
                return "DOCTOR_AVAILABILITY"
            return "DOCTOR_RAG"
        if re.search(r"\b(creneau|creneaux|disponibilite|disponibilites)\b", t) and re.search(
            r"\b(irm|irn|scanner|radio|radiographie|echographie|examen)\b", t
        ):
            return "EXAM_AVAILABILITY"
        if re.search(r"\b(documents?|pieces|ordonnance|apporter|fournir|preparation|comment|deroule|passe|preparer|jeun|duree|dure|examen|irm|scanner|radiographie|echo)\b", t):
            return "EXAM_RAG"
        return default if default in READ_ONLY_TOOLS else "GENERAL_RAG"

    def _planifier_etapes(self, message: str, route_wp3: str, intention: str | None, premier: str) -> tuple[tuple[str, str], ...]:
        """Plan borné (3 étapes max) : chaque outil répond à une partie du message."""
        if route_wp3 != "GENERAL_INFORMATION":
            return ()
        morceaux = self._decomposer(message)
        if len(morceaux) < 2:
            return ()
        etapes = []
        for morceau in morceaux:
            outil = self._outil_lecture(morceau, premier)
            # Le planning ne peut introduire ni outil d'écriture, ni nouvelle question.
            if outil in READ_ONLY_TOOLS:
                etapes.append((outil, morceau))
        return tuple(etapes) if len(etapes) > 1 else ()

    def _executer_un_outil(self, plan: Plan, question: str, session: dict | None = None) -> dict[str, Any]:
        """Uniquement des opérations de lecture. Ne touche jamais à booking.py ni SQLite en écriture."""
        if plan.tool not in READ_ONLY_TOOLS:
            return {"handled": False, "tool": plan.tool, "reason": "SAFE_LEGACY_HANDOFF"}
        try:
            if plan.tool == "DOCTOR_AVAILABILITY":
                if self.doctor_handler is None:
                    return {"handled": False, "tool": plan.tool, "reason": "DOCTOR_HANDLER_UNAVAILABLE"}
                reponse = self.doctor_handler(question, session=session)
                return {"handled": True, "tool": plan.tool,
                        "answer": reponse, "details": {"source": "SQLITE_DOCTOR_SCHEDULE"}}
            if plan.tool == "IDENTIFY_EXAM":
                from src.exams.intelligent_resolver import resoudre_examen
                # Le planificateur a déjà pu consommer l'unique appel LLM.
                # Ici, identification WP4 strictement déterministe ; le secours
                # Ollama n'est pas appelé une deuxième fois dans le même tour.
                result = resoudre_examen(question, utiliser_ollama=False, modele_ollama=self.model)
                return {"handled": True, "tool": plan.tool, "answer": result.get("message", "Pouvez-vous préciser l'examen ?"), "details": result}

            from src.qualification.appointment_router import traiter_demande_rag
            from src.exams.entity_extractor import extraire_entites
            mapping = {
                "GENERAL_RAG": "GENERAL_INFO",
                "EXAM_RAG": "EXAM_INFO",
                "DOCTOR_RAG": "GENERAL_INFO",
                "EXAM_AVAILABILITY": "CHECK_AVAILABILITY",
            }
            # Le chemin RAG existant vérifie les sources; les créneaux viennent de SQLite.
            resultat = traiter_demande_rag(
                question=question, intention=mapping[plan.tool],
                entites=extraire_entites(question),
            )
            return {
                "handled": True, "tool": plan.tool,
                "answer": resultat.get("answer", "Je n'ai pas trouvé de réponse fiable."),
                "details": resultat,
            }
        except Exception as exc:
            # Le pipeline historique prend le relais, sans inventer de réponse.
            return {"handled": False, "tool": plan.tool, "reason": type(exc).__name__}


    # MEDCALL_MULTI_RAG_GENERATION_V1

    def _collecter_contexte(self, plan, question, session=None):

        from src.rag.general_generator import generer_reponse
        from src.rag.exam_generator import generer_reponse_examen
        from src.rag.doctor_generator import generer_reponse_medecin
        from src.exams.entity_extractor import extraire_entites

        try:

            if plan.tool == "GENERAL_RAG":

                resultat = generer_reponse(
                    question,
                    retrieval_only=True
                )

            elif plan.tool == "EXAM_RAG":

                entites = extraire_entites(question) or {}

                resultat = generer_reponse_examen(
                    question,
                    modalite=entites.get("modality"),
                    anatomie=entites.get("anatomy"),
                    retrieval_only=True
                )

            elif plan.tool == "DOCTOR_RAG":

                resultat = generer_reponse_medecin(
                    question,
                    retrieval_only=True
                )

            else:

                # SQLite et WP4 : comportement existant.
                return self._executer_un_outil(
                    plan, question, session
                )

            return {
                "handled": True,
                "tool": plan.tool,
                "answer": resultat.get("answer", ""),
                "context": resultat.get("context", ""),
                "status": resultat.get("status"),
                "details": resultat
            }

        except Exception as exc:

            return {
                "handled": False,
                "tool": plan.tool,
                "reason": type(exc).__name__
            }


    def _executer_multi_rag(
        self, plan, question, session=None
    ):

        from src.agent.multi_rag_generator import (
            generer_reponses_multiples
        )

        observations = []
        contextes = []
        trace = []

        # MEDCALL_MULTI_RAG_CONTEXT_V1
        from src.exams.entity_extractor import extraire_entites

        # MEDCALL_MULTI_RAG_PERSISTENCE_V2

        dernier_examen = (
            session.get("dernier_examen")
            if session is not None else None
        )

        for index, (outil, sous_question) in enumerate(
            plan.steps[:3], start=1
        ):

            if outil not in READ_ONLY_TOOLS:
                continue

            identifiant = f"Q{index}"

            sous_plan = Plan(
                plan.route,
                outil,
                "MULTI_RAG_READ_ONLY",
                plan.model_used
            )

            question_recherche = sous_question
            contexte_herite = False

            if outil == "EXAM_RAG":

                entites = extraire_entites(
                    sous_question
                ) or {}

                modalite = entites.get("modality")
                anatomie = entites.get("anatomy")

                if modalite and anatomie:

                    lateralite = entites.get("laterality")

                    description = f"{modalite} {anatomie}"

                    if lateralite:
                        description += f" {lateralite}"

                    dernier_examen = {
                        "modality": modalite,
                        "anatomy": anatomie,
                        "laterality": lateralite,
                        "description": description,
                    }

                    if session is not None:
                        session["dernier_examen"] = dernier_examen
                        session["_wp7_exam"] = description

                elif modalite or anatomie:

                    # Un nouvel examen partiel ne doit pas
                    # reutiliser arbitrairement le precedent.
                    dernier_examen = None

                    if session is not None:
                        session["dernier_examen"] = None

                elif dernier_examen:

                    q = normaliser(sous_question)

                    contextuelle = bool(re.search(
                        r"\b(?:documents?|pieces|ordonnance|"
                        r"apporter|fournir|preparation|"
                        r"preparer|duree|dure|jeun|"
                        r"cet examen|resultats?)\b",
                        q
                    ))

                    if contextuelle:

                        question_recherche = (
                            sous_question
                            + " pour l'examen "
                            + dernier_examen.get(
                                "description",
                                dernier_examen["modality"]
                                + " "
                                + dernier_examen["anatomy"]
                            )
                        )

                        contexte_herite = True

            observation = self._collecter_contexte(
                sous_plan,
                question_recherche,
                session
            )

            # Secours administratif sans generation.
            if (
                outil == "EXAM_RAG"
                and observation.get("status") == "NO_CONTEXT"
                and re.search(
                    r"\b(?:documents?|pieces|ordonnance|"
                    r"apporter|fournir)\b",
                    normaliser(sous_question)
                )
            ):

                plan_secours = Plan(
                    plan.route,
                    "GENERAL_RAG",
                    "ADMIN_DOCUMENT_FALLBACK"
                )

                secours = self._collecter_contexte(
                    plan_secours,
                    sous_question,
                    session
                )

                if (
                    secours.get("handled")
                    and secours.get("status") in {
                        "CONTEXT_READY", "SUCCESS"
                    }
                ):

                    observation = secours
                    outil = "GENERAL_RAG"

            print(
                "[MULTI RAG CONTEXT]",
                identifiant,
                "| Herite :", contexte_herite,
                "| Outil :", outil,
                "| Recherche :", question_recherche
            )

            contexte = observation.get("context", "")
            reponse = observation.get("answer", "")

            needs_generation = (
                observation.get("status") == "CONTEXT_READY"
                and bool(contexte.strip())
            )

            if needs_generation:

                contextes.append({
                    "id": identifiant,
                    "question": question_recherche,
                    "context": contexte
                })

            observations.append({
                "id": identifiant,
                "answer": reponse,
                "needs_generation": needs_generation
            })

            trace.append({
                "id": identifiant,
                "tool": outil,
                "handled": bool(
                    observation.get("handled")
                ),
                "status": observation.get(
                    "status",
                    "SUCCESS" if observation.get("handled")
                    else "FAILED"
                ),
                "needs_generation": needs_generation,
                "context_inherited": contexte_herite
            })

        # Un seul appel pour toutes les parties documentaires.
        reponses_llm = {}

        if contextes:

            reponses_llm = generer_reponses_multiples(
                contextes,
                model="qwen2.5:3b"
            )

        # Assemblage dans l'ordre original.
        # Les faits SQLite ne sont jamais regeneres.
        reponses = []

        for observation in observations:

            identifiant = observation["id"]

            if observation["needs_generation"]:

                answer = reponses_llm.get(
                    identifiant,
                    "Je ne peux pas fournir une reponse "
                    "documentaire fiable a cette question."
                )

                for item in trace:
                    if item["id"] == identifiant:
                        item["generation_status"] = (
                            "SUCCESS"
                            if identifiant in reponses_llm
                            else "GENERATION_FAILED"
                        )

            else:

                answer = observation.get("answer") or (
                    "Je ne dispose pas d'une reponse "
                    "fiable a cette partie de votre demande."
                )

            reponses.append(answer.strip())

        if session is not None:

            session["agent_last_actions"] = trace

        if not reponses:

            return {
                "handled": False,
                "tool": plan.tool,
                "reason": "NO_READABLE_OBSERVATION"
            }

        return {
            "handled": True,
            "tool": "MULTI_STEP_READ_ONLY",
            "answer": "\n\n".join(reponses),
            "details": {
                "steps": trace,
                "documentary_questions": len(contextes),
                "generated_answers": len(reponses_llm)
            }
        }


    def executer(self, plan: Plan, question: str, session: dict | None = None) -> dict[str, Any]:
        """Exécute jusqu'à trois consultations, observe leurs résultats, puis rend une synthèse fidèle.

        Les routes de réservation/annulation ne passent jamais dans cette boucle.
        Les réponses sont assemblées sans demander au LLM d'inventer un fait.
        """
        if plan.route != "GENERAL_INFORMATION" or plan.tool not in READ_ONLY_TOOLS:
            return {"handled": False, "tool": plan.tool, "reason": "SAFE_LEGACY_HANDOFF"}
        if not plan.steps:
            resultat = self._executer_un_outil(plan, question, session)
            if session is not None and resultat.get("handled"):
                session["agent_last_actions"] = [{"tool": plan.tool, "status": "SUCCESS"}]
            return resultat
        return self._executer_multi_rag(
            plan, question, session
        )

    def _executer_multi_legacy(
        self, plan, question, session=None
    ):
        # Ancienne implementation conservee pour comparaison.
        reponses = []
        trace = []
        for outil, sous_question in plan.steps[:3]:
            if outil not in READ_ONLY_TOOLS:
                continue
            sous_plan = Plan(plan.route, outil, "MULTI_STEP_READ_ONLY", plan.model_used)
            observation = self._executer_un_outil(sous_plan, sous_question, session)
            trace.append({"tool": outil, "handled": bool(observation.get("handled")),
                          "reason": observation.get("reason", "")})
            if observation.get("handled") and observation.get("answer"):
                reponses.append(observation["answer"].strip())
            else:
                reponses.append("Je ne dispose pas d'une réponse fiable à cette partie de votre demande.")
        if session is not None:
            session["agent_last_actions"] = trace
        if not reponses:
            return {"handled": False, "tool": plan.tool, "reason": "NO_READABLE_OBSERVATION"}
        return {"handled": True, "tool": "MULTI_STEP_READ_ONLY",
                "answer": "\n\n".join(reponses), "details": {"steps": trace}}


if __name__ == "__main__":
    # Test rapide, sans modèles et sans accès à la base SQLite.
    agent = MedCallOrchestrator(use_ollama=False)
    exemples = [
        ("Je veux réserver une IRM du genou", "NEW_APPOINTMENT", "BOOK_APPOINTMENT"),
        ("Je veux annuler mon rendez-vous", "EXISTING_APPOINTMENT", "BOOK_APPOINTMENT"),
        ("Quels sont vos horaires ?", "GENERAL_INFORMATION", "GENERAL_INFO"),
        ("Comment se déroule une IRM ?", "GENERAL_INFORMATION", "EXAM_INFO"),
        ("Je voudrais une pizza", "HUMAN_TRANSFER", "BOOK_APPOINTMENT"),
    ]
    for message, route, intention in exemples:
        print(message, "->", agent.planifier(message, route, intention).dict())
