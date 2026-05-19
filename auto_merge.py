import time
import subprocess
import sys

def check_execution_status(execution_name, project, region):
    cmd = [
        "gcloud", "run", "jobs", "executions", "describe", execution_name,
        "--project", project,
        "--region", region,
        "--format", "value(status.conditions[0].type,status.conditions[0].status)"
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        output = result.stdout.strip().split()
        if len(output) >= 2:
            return output[0], output[1]
    except subprocess.CalledProcessError as e:
        print(f"Error checking status: {e.stderr}")
    return None, None

def main():
    execution_name = "worker-pool-v2-ztvfn"
    project = "respuestas-men"
    region = "us-central1"
    
    print(f"Monitoreando ejecucion: {execution_name}...")
    
    while True:
        cond_type, cond_status = check_execution_status(execution_name, project, region)
        
        if cond_type == "Completed":
            if cond_status == "True":
                print("\n[+] El Worker Pool ha finalizado exitosamente!")
                print("Lanzando Fase 3: merge-faiss-indexes...")
                
                # Lanzar el merge job
                merge_cmd = [
                    "gcloud", "run", "jobs", "execute", "merge-faiss-indexes",
                    "--project", project,
                    "--region", region,
                    "--async"
                ]
                subprocess.run(merge_cmd)
                print("Fase 3 iniciada en background.")
                break
            elif cond_status == "False":
                print("\n[-] El Worker Pool finalizo con errores. No se lanzara el Merge automatico.")
                break
                
        print(".", end="", flush=True)
        time.sleep(30)

if __name__ == "__main__":
    main()
