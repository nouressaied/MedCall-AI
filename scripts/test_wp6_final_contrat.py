"""10 tests isolés sans ouvrir la base SQLite."""
from types import SimpleNamespace
from src.agent.wp6_contract import build_booking_contract,validate_contract,safe_log_contract
from src.agent.agent_planner import CentralAgentPlanner
from src.agent.decision_validator import valider_execution_booking

def main():
    mem=SimpleNamespace(booking_state="EXAM_TO_CONFIRM",exam_id="EX_TEST",patient_name=None,modality="IRM",anatomy="genou",laterality="gauche",date=None,time=None)
    dialogue=SimpleNamespace(memoire=mem)
    plan=SimpleNamespace(action="IDENTIFY_EXAM",model_json={"sentiment":{"label":"NEUTRAL"}})
    trace={"executed_tool":"PROTECTED_BOOKING_DIALOGUE","observed_next_action":"ASK_EXAM_CONFIRMATION"}
    result={"status":"EXAM_TO_CONFIRM","answer":"Confirmez cet examen ?"}
    c=build_booking_contract(plan,dialogue,result,trace,1)
    assert validate_contract(c) and c["entities"]["laterality"]=="gauche";print("OK 1 JSON et entités")
    assert c["response"]=="Confirmez cet examen ?" and safe_log_contract(c)["response"]!=c["response"];print("OK 2 réponse validée et log masqué")
    assert c["exam"]["resolved_via_wp4"] and not c["exam"]["confirmed_by_patient"];print("OK 3 examen reconnu, pas confirmé")
    mem.booking_state="EXAM_CONFIRMED";c=build_booking_contract(plan,dialogue,result,trace,1);assert c["exam"]["confirmed_by_patient"];print("OK 4 confirmation patient")
    mem.patient_name="DONNEE PRIVEE";c=build_booking_contract(plan,dialogue,result,trace,0);assert "DONNEE PRIVEE" not in str(c) and "patient_name" in c["information_collected"];print("OK 5 confidentialité")
    c["llm_calls"]=2
    try:validate_contract(c);raise AssertionError("budget")
    except ValueError:print("OK 6 budget bloqué")
    c["llm_calls"]=0;c["can_write_sqlite_directly"]=True
    try:validate_contract(c);raise AssertionError("mutation")
    except ValueError:print("OK 7 SQL bloqué")
    called=[]
    def transport(p):called.append(p);return {"action":"IDENTIFY_EXAM","sentiment":{"label":"NEUTRAL"}}
    a=CentralAgentPlanner(transport=transport)
    p=a.plan("IRM genou","NEW_APPOINTMENT",booking_state="IDLE")
    assert p.llm_calls==1 and len(called)==1 and p.model_json["sentiment"]["label"]=="NEUTRAL";print("OK 8 unique appel et JSON du modèle")
    p=a.plan("oui","NEW_APPOINTMENT",booking_state="EXAM_TO_CONFIRM");assert p.llm_calls==0 and len(called)==1;print("OK 9 confirmation sans LLM")
    assert not valider_execution_booking({"route":"NEW_APPOINTMENT","action":"CREATE_APPOINTMENT","can_write_sqlite":False},"IDLE")["authorized"];print("OK 10 mutation rejetée")
    print("10/10 tests isolés réussis; 0 écriture SQLite")
if __name__=="__main__":main()
