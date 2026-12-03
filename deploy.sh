#!/usr/bin/env bash
# Deploy OpenOntology MVP to Google Cloud Run.
set -euo pipefail

PROJECT_ID="${GCP_PROJECT:-openontology-mvp}"
REGION="${REGION:-europe-west2}"
SERVICE="${SERVICE:-openontology}"
IMAGE="gcr.io/${PROJECT_ID}/${SERVICE}:latest"

export PATH="${HOME}/google-cloud-sdk/bin:${PATH}"

echo "Project: ${PROJECT_ID}"
echo "Region:  ${REGION}"
echo "Service: ${SERVICE}"

gcloud config set account "${GCLOUD_ACCOUNT:-dashsanat2024@gmail.com}"
gcloud config set project "${PROJECT_ID}"

gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  containerregistry.googleapis.com \
  --project "${PROJECT_ID}"

gcloud builds submit --tag "${IMAGE}" --project "${PROJECT_ID}"

gcloud run deploy "${SERVICE}" \
  --image "${IMAGE}" \
  --platform managed \
  --region "${REGION}" \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 1 \
  --timeout 300 \
  --max-instances 3 \
  --set-env-vars "OXIGRAPH_URL=" \
  --project "${PROJECT_ID}"

gcloud run services describe "${SERVICE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --format='value(status.url)'
