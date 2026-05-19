import pickle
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

try:
    with open("index.pkl", "rb") as f:
        docstore, index_to_docstore_id = CustomUnpickler(f).load()
    print("Successfully loaded docstore!")
    print(f"Total documents: {len(docstore._dict)}")
    first_key = list(docstore._dict.keys())[0]
    first_doc = docstore._dict[first_key]
    print(f"Sample doc type: {type(first_doc)}")
    
    # Check if we have page_content and metadata
    page_content = getattr(first_doc, 'page_content', None) or first_doc.__dict__.get('page_content')
    metadata = getattr(first_doc, 'metadata', None) or first_doc.__dict__.get('metadata')
    print(f"Sample doc length: {len(page_content) if page_content else 'None'}")
    print(f"Sample doc metadata: {metadata}")
except Exception as e:
    print(f"Error: {e}")
