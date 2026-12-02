"""Test WP6 isolé : aucun réseau, aucune écriture SQLite.
Lancer : python -m scripts.test_wp6_conformite
"""
from unittest.mock import patch
import sys
from types import ModuleType
from src.agent.orchestrator import MedCallOrchestrator, Plan


def run():
    agent = MedCallOrchestrator(use_ollama=True)
    cases = [
        ("Je voudrais réserver une IRM", "NEW_APPOINTMENT", "BOOK_APPOINTMENT", "BOOKING_DIALOGUE"),
        ("Je veux annuler mon RDV", "EXISTING_APPOINTMENT", "BOOK_APPOINTMENT", "EXISTING_APPOINTMENT_DIALOGUE"),
        ("Commander une pizza", "HUMAN_TRANSFER", "BOOK_APPOINTMENT", "HUMAN_TRANSFER"),
    ]
    for text, route, intent, tool in cases:
        with patch.object(agent, "_ollama", side_effect=AssertionError("LLM sur parcours sensible")):
            plan = agent.planifier(text, route, intent)
        assert plan.tool == tool and plan.llm_calls == 0
        assert plan.decision["exam_validated"] is False
        print("OK route protégée :", route)

    with patch.object(agent, "_ollama", return_value={
        "tool": "EXAM_RAG", "action": "RESERVE", "sentiment": "NEUTRAL",
        "entities": {"modality": "IRM", "patient_name": "Nom fictif"},
        "information_collected": ["modality", "patient_name", "SQL_QUERY"]
    }):
        # La méthode _ollama est substituée, donc le compteur natif n'est pas incrémenté.
        plan = agent.planifier("Comment se déroule une IRM ?", "GENERAL_INFORMATION", "EXAM_INFO")
    assert plan.tool == "EXAM_RAG"
    assert plan.decision["action"] == "CONSULT_INFORMATION"
    assert plan.decision["exam_validated"] is False
    assert "SQL_QUERY" not in plan.decision["information_collected"]
    print("OK JSON normalisé ; aucune action SQL prise dans les données du LLM")

    # La vraie limite d'appels HTTP est testée en remplaçant urlopen.
    class FakeResponse:
        def __enter__(self): return self
        def __exit__(self, *args): return None
    import io, json
    with patch("src.agent.orchestrator.urllib.request.urlopen", return_value=io.BytesIO(json.dumps({
        "message": {"content": '{"tool":"GENERAL_RAG"}'}}
    ).encode())) as mocked:
        agent.llm_calls = 0
        response1 = agent._ollama("horaires", "GENERAL_INFORMATION", "GENERAL_INFO")
        response2 = agent._ollama("horaires", "GENERAL_INFORMATION", "GENERAL_INFO")
    assert response1["tool"] == "GENERAL_RAG" and response2 is None
    assert mocked.call_count == 1 and agent.llm_calls == 1
    print("OK maximum 1 appel Ollama par tour du planificateur")

    # Aucun 2e appel à Ollama pendant l'identification de l'examen.
    from unittest.mock import Mock
    fake_exam_pkg = ModuleType("src.exams")
    fake_exam_pkg.__path__ = []
    fake_resolver_mod = ModuleType("src.exams.intelligent_resolver")
    resolver = Mock(return_value={"status": "NEED_CLARIFICATION", "message": "Quel examen ?"})
    fake_resolver_mod.resoudre_examen = resolver
    with patch.dict(sys.modules, {"src.exams": fake_exam_pkg,
                                  "src.exams.intelligent_resolver": fake_resolver_mod}):
        outcome = agent._executer_un_outil(Plan("GENERAL_INFORMATION", "IDENTIFY_EXAM", "TEST"), "Quel examen ?")
        assert outcome["handled"]
        assert resolver.call_args.kwargs["utiliser_ollama"] is False
    print("OK IDENTIFY_EXAM ne relance pas Ollama")


    # MEDCALL_MULTI_RAG_TEST_V2

    question = (
        "Quels sont vos horaires et "
        "comment se deroule une IRM du genou ?"
    )

    multi = agent.planifier(
        question,
        "GENERAL_INFORMATION",
        "GENERAL_INFO"
    )

    assert len(multi.steps) == 2

    def fake_retrieval(plan, question, session=None):

        contexts = {
            "GENERAL_RAG": "Le centre ouvre de 8h a 18h.",
            "EXAM_RAG": "Le patient reste immobile pendant l'IRM."
        }

        assert plan.tool in contexts

        return {
            "handled": True,
            "tool": plan.tool,
            "status": "CONTEXT_READY",
            "answer": "",
            "context": contexts[plan.tool],
            "details": {}
        }

    generated = {
        "Q1": "Le centre ouvre de 8h a 18h.",
        "Q2": "Le patient reste immobile pendant l'IRM."
    }

    session = {}

    with patch.object(
        agent,
        "_collecter_contexte",
        side_effect=fake_retrieval
    ) as retrieval:

        with patch(
            "src.agent.multi_rag_generator.generer_reponses_multiples",
            return_value=generated
        ) as generation:

            with patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("Appel reseau interdit")
            ) as network:

                outcome = agent.executer(
                    multi, question, session
                )

    assert outcome["handled"]
    assert outcome["tool"] == "MULTI_STEP_READ_ONLY"

    assert retrieval.call_count == 2
    assert generation.call_count == 1
    assert network.call_count == 0

    tools = [
        call.args[0].tool
        for call in retrieval.call_args_list
    ]

    assert tools == ["GENERAL_RAG", "EXAM_RAG"]

    args, kwargs = generation.call_args

    contexts = (
        args[0] if args
        else kwargs.get("contextes")
    )

    assert len(contexts) == 2

    assert generated["Q1"] in outcome["answer"]
    assert generated["Q2"] in outcome["answer"]

    assert (
        outcome["answer"].index(generated["Q1"])
        < outcome["answer"].index(generated["Q2"])
    )

    print("OK 2 recherches documentaires")
    print("OK 1 generation multi-RAG")
    print("OK 2 reponses conservees dans le bon ordre")
    print("OK aucun appel reseau reel")

    print("BILAN 7/7 : WP6 tests isolés réussis")

if __name__ == "__main__":
    run()
