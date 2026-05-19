import os
import json
import uuid
import datetime
import win32com.client
from pathlib import Path

# Configuración de rutas
PST_DIR = r"D:\Respuesta MEN\Fuentes"  # <-- Buscará los PST en toda la carpeta Fuentes y subcarpetas
OUTPUT_DIR = r"D:\Respuesta MEN\datos_extraidos" # <-- Carpeta de salida

def sanitize_filename(filename):
    """Limpia el nombre de archivo para evitar caracteres no válidos en Windows."""
    if not filename:
        return "sin_asunto"
    keepcharacters = (' ', '.', '_', '-')
    return "".join(c for c in filename if c.isalnum() or c in keepcharacters).rstrip()

def extract_pst_data(pst_file_path, output_base_dir):
    """
    Se conecta a Outlook, carga el archivo PST, extrae todos los correos 
    y los guarda en formato JSONL junto con sus adjuntos.
    """
    print(f"[*] Iniciando extracción de: {pst_file_path}")
    
    # Crear carpetas de salida
    pst_name = Path(pst_file_path).stem
    pst_out_dir = os.path.join(output_base_dir, pst_name)
    attachments_dir = os.path.join(pst_out_dir, "adjuntos")
    os.makedirs(attachments_dir, exist_ok=True)
    
    jsonl_out_path = os.path.join(pst_out_dir, f"{pst_name}_correos.jsonl")
    
    # Conexión a Outlook usando COM
    try:
        outlook = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
    except Exception as e:
        print(f"[!] Error conectando a Outlook: {e}")
        print("Asegúrate de tener Outlook instalado y configurado en este equipo de Windows.")
        return

    # Añadir el PST a Outlook
    try:
        outlook.AddStore(pst_file_path)
    except Exception as e:
        print(f"[!] No se pudo cargar el PST {pst_file_path}. ¿Ya está abierto en Outlook? Error: {e}")
        # Si ya está montado, continuamos e intentamos buscarlo

    # Buscar el nodo (Store) que corresponde al PST
    pst_folder = None
    for store in outlook.Stores:
        if store.FilePath and store.FilePath.lower() == pst_file_path.lower():
            pst_folder = store.GetRootFolder()
            break
            
    if not pst_folder:
        print(f"[!] No se encontró la carpeta raíz para el PST en Outlook.")
        return

    # Función recursiva para procesar carpetas
    def process_folder(folder, jsonl_file):
        print(f"  -> Procesando carpeta: {folder.Name} ({folder.Items.Count} elementos)")
        for item in folder.Items:
            try:
                # Comprobar si es un correo (MailItem)
                if item.Class == 43:  # olMail = 43
                    mail_data = {
                        "id": str(uuid.uuid4()),
                        "source_pst": pst_name,
                        "folder": folder.Name,
                        "subject": item.Subject,
                        "sender": item.SenderName,
                        "to": item.To,
                        "date": item.SentOn.strftime("%Y-%m-%d %H:%M:%S") if item.SentOn else None,
                        "body": item.Body,
                        "attachments": []
                    }
                    
                    # Extraer adjuntos
                    for attachment in item.Attachments:
                        # Ignorar imágenes incrustadas pequeñas si se desea, aquí extraemos todo
                        try:
                            # Generar un nombre único para el adjunto para evitar sobreescrituras
                            att_filename = sanitize_filename(attachment.FileName)
                            safe_name = f"{mail_data['id'][:8]}_{att_filename}"
                            att_path = os.path.join(attachments_dir, safe_name)
                            attachment.SaveAsFile(att_path)
                            mail_data["attachments"].append(att_path)
                        except Exception as att_e:
                            print(f"     [!] Error guardando adjunto {attachment.FileName}: {att_e}")

                    # Guardar el JSON del correo
                    jsonl_file.write(json.dumps(mail_data, ensure_ascii=False) + "\n")
            except Exception as e:
                # Ignorar elementos corruptos o que no sean correos (ej. citas, contactos)
                pass
                
        # Procesar subcarpetas
        for subfolder in folder.Folders:
            process_folder(subfolder, jsonl_file)

    # Abrir archivo JSONL para escritura y empezar a recorrer
    with open(jsonl_out_path, 'w', encoding='utf-8') as f:
        process_folder(pst_folder, f)
        
    print(f"[*] Extracción completada para {pst_name}. Correos en: {jsonl_out_path}")
    
    # Opcional: Quitar el PST de Outlook para no llenar el perfil
    try:
        outlook.RemoveStore(pst_folder)
    except Exception as e:
        print(f"    (Nota: No se pudo desmontar el PST automáticamente: {e})")

if __name__ == "__main__":
    # Asegurar que el directorio de salida exista
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Procesar todos los PST en la carpeta y subcarpetas indicadas
    import glob
    pst_files = glob.glob(os.path.join(PST_DIR, "**", "*.pst"), recursive=True)
    
    if not pst_files:
        print(f"No se encontraron archivos .pst en {PST_DIR} ni en sus subcarpetas.")
    else:
        for pst_path in pst_files:
            extract_pst_data(pst_path, OUTPUT_DIR)
