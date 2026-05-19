import pickle
import sys

print("Loading index.pkl...")
try:
    with open("index.pkl", "rb") as f:
        docstore, index_to_docstore_id = pickle.load(f)
    print("Loaded successfully!")
    
    # Fix the documents
    docs_fixed = 0
    for doc_id, doc in docstore._dict.items():
        if not hasattr(doc, "__fields_set__"):
            doc.__fields_set__ = set(doc.__dict__.keys())
            docs_fixed += 1
        elif '__fields_set__' not in doc.__dict__:
            doc.__dict__['__fields_set__'] = set(doc.__dict__.keys())
            docs_fixed += 1
            
    print(f"Fixed {docs_fixed} documents.")
    
    with open("index_fixed.pkl", "wb") as f:
        pickle.dump((docstore, index_to_docstore_id), f)
    print("Saved index_fixed.pkl successfully!")
    
except Exception as e:
    print(f"Error: {type(e).__name__} - {e}")
    sys.exit(1)
