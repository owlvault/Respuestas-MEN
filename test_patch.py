import pickle
from langchain_core.documents import Document

# Create a mock state missing __fields_set__
mock_state = {'__dict__': {'page_content': 'hello', 'metadata': {}}}

# Create an empty document
doc = Document.__new__(Document)

try:
    doc.__setstate__(mock_state)
    print("Default __setstate__ succeeded?!")
except Exception as e:
    print(f"Default __setstate__ failed with: {type(e).__name__}: {e}")

# Apply patch
original_setstate = Document.__setstate__
def safe_document_setstate(self, state):
    if '__fields_set__' not in state:
        state['__fields_set__'] = set(state.get('__dict__', {}).keys())
    original_setstate(self, state)

Document.__setstate__ = safe_document_setstate

# Test again
try:
    doc.__setstate__(mock_state)
    print("Patched __setstate__ succeeded!")
except Exception as e:
    print(f"Patched __setstate__ failed with: {type(e).__name__}: {e}")
