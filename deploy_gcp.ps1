# deploy_gcp.ps1 - Script de despliegue completo en GCP
# Proyecto: respuestas-men
#
# USO:
#   .\deploy_gcp.ps1              - Despliega todo (backend + indexador)
#   .\deploy_gcp.ps1 -OnlyIndex  - Solo despliega y ejecuta el indexador
#   .\deploy_gcp.ps1 -OnlyBackend - Solo despliega el backend API
#   .\deploy_gcp.ps1 -CheckPerms - Configura IAM y verifica permisos Drive
# ======================================================================
param(
    [switch]$OnlyIndex,
    [switch]$OnlyBackend,
    [switch]$CheckPerms
)

# === Variables del proyecto =========================================
$PROJECT_ID      = "respuestas-men"
$REGION          = "us-central1"
$SA_EMAIL        = "resp-men@respuestas-men.iam.gserviceaccount.com"
$BUCKET_NAME     = "respuestas-men-fuentes"
$DRIVE_FOLDER_ID = "1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C"

# === Nombres de recursos Cloud =======================================
$BACKEND_SERVICE  = "respuestas-men-backend"
$INDEXER_JOB      = "motor-extraccion-nube"
$INDEXER_IMAGE    = "gcr.io/$PROJECT_ID/rag-indexer:latest"
$BACKEND_IMAGE    = "gcr.io/$PROJECT_ID/respuestas-men-backend:latest"

# === Directorio raiz del proyecto ===================================
$WORKSPACE = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host ""
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "  DESPLIEGUE RESPUESTAS MEN - GCP" -ForegroundColor Cyan
Write-Host "  Proyecto: $PROJECT_ID | Region: $REGION" -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host ""

# === Funcion de utilidad ============================================
function Run-Step {
    param([string]$Titulo, [scriptblock]$Codigo)
    Write-Host "[>>] $Titulo" -ForegroundColor Yellow
    & $Codigo
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [ERROR] Fallo el paso: $Titulo" -ForegroundColor Red
        exit 1
    }
    Write-Host "  [OK] Completado`n" -ForegroundColor Green
}

# ====================================================================
# PASO 0: Autenticacion y configuracion del proyecto
# ====================================================================
Run-Step "Configurar proyecto GCP activo" {
    gcloud config set project $PROJECT_ID
}

Run-Step "Habilitar APIs requeridas" {
    gcloud services enable `
        run.googleapis.com `
        cloudbuild.googleapis.com `
        aiplatform.googleapis.com `
        drive.googleapis.com `
        firestore.googleapis.com `
        storage.googleapis.com `
        --project=$PROJECT_ID
}

# ====================================================================
# PASO 1: Configurar IAM - Roles del Service Account
# ====================================================================
if ($CheckPerms -or (-not $OnlyIndex -and -not $OnlyBackend)) {
    Write-Host "[>>] Configurando roles IAM del Service Account" -ForegroundColor Yellow

    $roles = @(
        "roles/aiplatform.user",
        "roles/storage.objectAdmin",
        "roles/datastore.user",
        "roles/run.invoker"
    )

    foreach ($role in $roles) {
        Write-Host "   Asignando $role ..."
        gcloud projects add-iam-policy-binding $PROJECT_ID `
            --member="serviceAccount:$SA_EMAIL" `
            --role="$role" `
            --condition=None `
            --quiet
    }
    Write-Host "  [OK] Roles IAM configurados`n" -ForegroundColor Green

    # Verificar / crear bucket GCS
    Write-Host "[>>] Verificando bucket GCS: $BUCKET_NAME" -ForegroundColor Yellow
    gcloud storage buckets describe "gs://$BUCKET_NAME" 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "   Bucket no existe. Creando gs://$BUCKET_NAME ..."
        gcloud storage buckets create "gs://$BUCKET_NAME" `
            --project=$PROJECT_ID `
            --location=$REGION `
            --uniform-bucket-level-access
    } else {
        Write-Host "   [OK] Bucket gs://$BUCKET_NAME ya existe." -ForegroundColor Green
    }
    Write-Host ""

    # Instrucciones para permiso Drive (manual - GCP no puede auto-concederlo)
    Write-Host "=======================================================" -ForegroundColor Magenta
    Write-Host "  ACCION MANUAL REQUERIDA - Permisos Google Drive" -ForegroundColor Magenta
    Write-Host "=======================================================" -ForegroundColor Magenta
    Write-Host ""
    Write-Host "  El Service Account NECESITA acceso a tu carpeta Drive."
    Write-Host "  GCP NO puede auto-conceder este permiso."
    Write-Host ""
    Write-Host "  PASOS:" -ForegroundColor White
    Write-Host "  1. Abre Google Drive: https://drive.google.com"
    Write-Host "  2. Localiza la carpeta con las fuentes del MEN"
    Write-Host "  3. Clic derecho -> Compartir -> Agrega este correo:"
    Write-Host ""
    Write-Host "     $SA_EMAIL" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  4. Rol: Lector (Viewer)"
    Write-Host "  5. Confirmar sin enviar notificacion"
    Write-Host ""
    Write-Host "  Si es Shared Drive:"
    Write-Host "  -> Panel Shared Drive -> Administrar miembros -> Agrega SA como Lector"
    Write-Host ""

    # Verificar acceso Drive
    Write-Host "[>>] Verificando acceso Drive del Service Account..." -ForegroundColor Yellow
    python grant_drive_access.py --check

    if ($CheckPerms) { exit 0 }
}

# ====================================================================
# PASO 2: Construir y desplegar el Cloud Run Job (Indexador)
# ====================================================================
if (-not $OnlyBackend) {
    Write-Host ""
    Write-Host "----------------------------------------------------" -ForegroundColor Blue
    Write-Host "  [A] INDEXADOR - Cloud Run Job" -ForegroundColor Blue
    Write-Host "----------------------------------------------------" -ForegroundColor Blue

    Run-Step "Construir imagen Docker del indexador" {
        gcloud builds submit "$WORKSPACE\src\rag-indexer" `
            --tag=$INDEXER_IMAGE `
            --project=$PROJECT_ID `
            --timeout=20m
    }

    Run-Step "Crear o actualizar Cloud Run Job $INDEXER_JOB" {
        $jobCheck = gcloud run jobs describe $INDEXER_JOB --region=$REGION --project=$PROJECT_ID 2>&1
        if ($LASTEXITCODE -eq 0) {
            gcloud run jobs update $INDEXER_JOB `
                --image=$INDEXER_IMAGE `
                --region=$REGION `
                --project=$PROJECT_ID `
                --set-env-vars="GDRIVE_FOLDER_ID=$DRIVE_FOLDER_ID,BUCKET_NAME=$BUCKET_NAME,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GCP_REGION=$REGION"
        } else {
            gcloud run jobs create $INDEXER_JOB `
                --image=$INDEXER_IMAGE `
                --region=$REGION `
                --project=$PROJECT_ID `
                --service-account=$SA_EMAIL `
                --memory=4Gi `
                --cpu=2 `
                --max-retries=1 `
                --task-timeout=3600s `
                --set-env-vars="GDRIVE_FOLDER_ID=$DRIVE_FOLDER_ID,BUCKET_NAME=$BUCKET_NAME,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GCP_REGION=$REGION"
        }
    }

    Write-Host "[>>] Ejecutando Cloud Run Job (indexacion completa)..." -ForegroundColor Yellow
    Write-Host "  Este proceso puede tomar 30-90 minutos." -ForegroundColor Gray
    Write-Host "  Monitorea el progreso en Firestore o en el dashboard." -ForegroundColor Gray
    Write-Host ""

    gcloud run jobs execute $INDEXER_JOB `
        --region=$REGION `
        --project=$PROJECT_ID `
        --wait

    Write-Host "  [OK] Job de indexacion completado.`n" -ForegroundColor Green
}

# ====================================================================
# PASO 3: Construir y desplegar el Backend (Cloud Run Service)
# ====================================================================
if (-not $OnlyIndex) {
    Write-Host ""
    Write-Host "----------------------------------------------------" -ForegroundColor Blue
    Write-Host "  [BACKEND] API FastAPI - Cloud Run Service" -ForegroundColor Blue
    Write-Host "----------------------------------------------------" -ForegroundColor Blue

    Run-Step "Construir imagen Docker del backend" {
        gcloud builds submit $WORKSPACE `
            --tag=$BACKEND_IMAGE `
            --project=$PROJECT_ID `
            --timeout=15m
    }

    Run-Step "Desplegar Cloud Run Service $BACKEND_SERVICE" {
        gcloud run deploy $BACKEND_SERVICE `
            --image=$BACKEND_IMAGE `
            --region=$REGION `
            --project=$PROJECT_ID `
            --platform=managed `
            --no-allow-unauthenticated `
            --service-account=$SA_EMAIL `
            --memory=2Gi `
            --cpu=1 `
            --set-env-vars="GDRIVE_FOLDER_ID=$DRIVE_FOLDER_ID,BUCKET_NAME=$BUCKET_NAME,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GCP_REGION=$REGION,GCS_MOUNT_DIR=/tmp/gcs_fuse"
    }

    $SERVICE_URL = gcloud run services describe $BACKEND_SERVICE `
        --region=$REGION `
        --project=$PROJECT_ID `
        --format="value(status.url)"

    Write-Host ""
    Write-Host "=======================================================" -ForegroundColor Green
    Write-Host "  DESPLIEGUE COMPLETADO EXITOSAMENTE" -ForegroundColor Green
    Write-Host "=======================================================" -ForegroundColor Green
    Write-Host ""
    Write-Host "  URL del backend:" -ForegroundColor White
    Write-Host "     $SERVICE_URL" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Endpoints disponibles:" -ForegroundColor White
    Write-Host "     GET  $SERVICE_URL/api/health"
    Write-Host "     POST $SERVICE_URL/api/sync_folder"
    Write-Host "     POST $SERVICE_URL/api/questions"
    Write-Host "     POST $SERVICE_URL/api/generate_answer"
    Write-Host ""
    Write-Host "  Firestore (telemetria indexacion):"
    Write-Host "     https://console.cloud.google.com/firestore/data/system_status?project=$PROJECT_ID"
    Write-Host ""
    Write-Host "  FAISS DB en GCS:"
    Write-Host "     https://console.cloud.google.com/storage/browser/$BUCKET_NAME/faiss_db?project=$PROJECT_ID"
    Write-Host ""
}
