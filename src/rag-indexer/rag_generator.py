import os
from dotenv import load_dotenv
load_dotenv()

from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate

# Configuración de rutas y variables de entorno
CHROMA_DB_DIR = r"D:\Respuesta MEN\faiss_db"  # <-- La misma ruta usada en document_indexer.py
# Asegúrate de configurar tu llave de API en tu entorno, o reemplazarla aquí directamente:
# os.environ["GOOGLE_API_KEY"] = "TU_LLAVE_AQUI"

def get_rag_response(user_query):
    print(f"[*] Recibiendo consulta: '{user_query}'")
    
    # 1. Conectar a la base de datos FAISS local
    print("[*] Conectando a la base de datos vectorial...")
    embeddings = HuggingFaceEmbeddings(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    vectorstore = FAISS.load_local(CHROMA_DB_DIR, embeddings, allow_dangerous_deserialization=True)
    
    # 2. Búsqueda Semántica (Recuperar los Top 20 fragmentos más relevantes)
    print("[*] Buscando fuentes relevantes...")
    retriever = vectorstore.as_retriever(search_kwargs={"k": 20})
    docs = retriever.invoke(user_query)
    
    if not docs:
        return "No se encontró información relevante en los documentos indexados para responder a esta pregunta."
        
    print(f"[*] Se encontraron {len(docs)} fragmentos relevantes.")
    
    # Construir el bloque de contexto con metadatos
    context_text = ""
    for idx, doc in enumerate(docs):
        # Los metadatos nos dicen de qué archivo vino
        source = doc.metadata.get('source', 'Fuente Desconocida')
        context_text += f"\n--- Fragmento {idx+1} [Fuente: {source}] ---\n{doc.page_content}\n"

    # 3. Preparar el LLM (Gemini 1.5 Flash)
    print("[*] Generando respuesta con Gemini 1.5 Flash...")
    llm = ChatGoogleGenerativeAI(
        model="gemini-1.5-flash",
        temperature=0.2, # Temperatura baja para mantener el rigor del informe
        max_output_tokens=8192
    )

    # 4. Prompt Engineering estricto
    prompt_template = """
Eres un analista experto encargado de generar informes detallados basados ESTRICTAMENTE en los documentos proporcionados.
Tu tarea es responder a la pregunta del usuario utilizando la información de las fuentes.

Reglas CRÍTICAS:
1. No inventes información. Si la respuesta no está en el contexto, indica claramente que no hay información suficiente en los archivos.
2. SIEMPRE debes citar tus fuentes. Al final de cada afirmación o párrafo importante, incluye el nombre del archivo fuente entre corchetes, ej: [NombreDelArchivo.pdf].
3. Estructura tu respuesta como un informe profesional, utilizando viñetas y subtítulos si es apropiado.

CONTEXTO RECUPERADO DE LA BASE DE DATOS:
{context}

PREGUNTA DEL USUARIO:
{question}

INFORME DETALLADO:
"""
    prompt = PromptTemplate(
        template=prompt_template,
        input_variables=["context", "question"]
    )
    
    # 5. Llamada a Gemini
    final_prompt = prompt.format(context=context_text, question=user_query)
    response = llm.invoke(final_prompt)
    
    return response.content

if __name__ == "__main__":
    print("="*50)
    print(" SISTEMA DE CONSULTA RAG - RESPUESTAS MEN ")
    print("="*50)
    
    # Verifica que exista la llave de API
    if "GOOGLE_API_KEY" not in os.environ:
        print("[!] ATENCIÓN: No se ha detectado la variable de entorno GOOGLE_API_KEY.")
        print("    Por favor configúrala antes de hacer consultas.")
        print("    Ejemplo: set GOOGLE_API_KEY=AIzaSy...")
        
    while True:
        consulta = input("\nIngresa el tema del que quieres un informe (o 'salir' para terminar):\n> ")
        if consulta.lower() in ['salir', 'exit', 'quit']:
            break
            
        try:
            respuesta = get_rag_response(consulta)
            print("\n" + "="*50)
            print(" INFORME GENERADO ")
            print("="*50)
            print(respuesta)
            print("="*50)
        except Exception as e:
            print(f"\n[!] Ocurrió un error al procesar la consulta: {e}")
