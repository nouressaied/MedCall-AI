"""Real-model parity on synthetic utterances, no DB writes."""
import os, gc, json
import numpy as np
from src.shared_encoder import get_encoder, encode, _cached
from src.frustration.neural_detector import NeuralFrustrationDetector
from src.rag import general_retriever as g, exam_retriever as e, doctor_retriever as d

def main():
    name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    texts=["Quels sont vos horaires ?", "IRM du genou droit", "Je suis vraiment mécontent", "Merci beaucoup", "Je souhaite parler au secrétariat"]
    os.environ["MEDCALL_SHARED_ENCODER"]="0"
    a=get_encoder(name,"cpu"); ref=encode(a,texts,convert_to_numpy=True,normalize_embeddings=True);del a
    detector=NeuralFrustrationDetector(); scores=[detector.score(t) for t in texts]; del detector;gc.collect()
    os.environ["MEDCALL_SHARED_ENCODER"]="1"
    b=get_encoder(name,"cpu"); assert b is get_encoder(name,"cpu")
    actual=encode(b,texts,convert_to_numpy=True,normalize_embeddings=True)
    np.testing.assert_allclose(ref,actual,rtol=1e-5,atol=1e-6)
    detector=NeuralFrustrationDetector(); assert detector.encoder is b
    np.testing.assert_allclose(scores,[detector.score(t) for t in texts],rtol=1e-5,atol=1e-6)
    assert g.charger_retriever()[0] is b
    assert e.charger_retriever()[0] is b
    assert d.charger_documents_medecins()[0] is b
    print(json.dumps({"embedding_max_abs_diff":float(np.max(np.abs(ref-actual))),"frustration_parity":True,"shared_instances":4,"cache":str(_cached.cache_info())},indent=2))
if __name__=="__main__":main()
