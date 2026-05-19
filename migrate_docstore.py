import pickle
import json
import io

class DummyDocument:
    def __init__(self, *args, **kwargs):
        pass
    def __setstate__(self, state):
        self.__dict__.update(state)
        if '__dict__' in state:
            self.__dict__.update(state['__dict__'])

class CustomUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if name == 'Document' and module in ['langchain_core.documents.base', 'langchain.schema.document']:
            return DummyDocument
        return super().find_class(module, name)

def main():
    print("Cargando index.pkl de forma segura (sin Pydantic)...")
    try:
        with open("index.pkl", "rb") as f:
            docstore, index_to_docstore_id = CustomUnpickler(f).load()
            
        print(f"Éxito! Se encontraron {len(docstore._dict)} documentos.")
        
        extracted_data = {}
        for doc_id, doc in docstore._dict.items():
            page_content = getattr(doc, 'page_content', None) or doc.__dict__.get('page_content', '')
            metadata = getattr(doc, 'metadata', None) or doc.__dict__.get('metadata', {})
            
            extracted_data[doc_id] = {
                "page_content": page_content,
                "metadata": metadata
            }
            
        print("Guardando datos puros en docstore.json...")
        with open("docstore.json", "w", encoding="utf-8") as f:
            json.dump(extracted_data, f, ensure_ascii=False, indent=2)
            
        print("Guardando mapeo de FAISS index_to_docstore_id.json...")
        with open("index_to_docstore_id.json", "w", encoding="utf-8") as f:
            json.dump(index_to_docstore_id, f)
            
        print("Migración completada. Ahora puedes reconstruir el motor RAG sin depender de index.pkl")
            
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()
