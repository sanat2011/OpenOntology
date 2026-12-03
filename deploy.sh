#!/usr/bin/env bash
# Deploy OpenOntology MVP to Google Cloud Run (cost-minimised for short demos).
# Idle cost ≈ $0 with min-instances=0. Delete the service after the showcase.
set -euo pipefail

PROJECT_ID="${GCP_PROJECT:-arthavi-492410}"
REGION="${REGION:-asia-south1}"
SERVICE="${SERVICE:-openontology}"
IMAGE="gcr.io/${PROJECT_ID}/${SERVICE}:latest"

export PATH="${HOME}/google-cloud-sdk/bin:${PATH}"

echo "Project: ${PROJECT_ID}"
echo "Region:  ${REGION}"
echo "Service: ${SERVICE}"
echo "Cost profile: scale-to-zero, max 1 instance, 1Gi RAM, CPU throttling on"

gcloud config set account "${GCLOUD_ACCOUNT:-dashsanat2024@gmail.com}"
gcloud config set project "${PROJECT_ID}"

# APIs are likely already enabled on Arthavi; enable is idempotent/cheap
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  containerregistry.googleapis.com \
  --project "${PROJECT_ID}"

gcloud builds submit --tag "${IMAGE}" --project "${PROJECT_ID}"

gcloud run deploy "${SERVICE}" \
  --image "${IMAGE}" \
  --platform managed \
  --region "${REGION}" \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --concurrency 40 \
  --timeout 120 \
  --min-instances 0 \
  --max-instances 1 \
  --cpu-throttling \
  --execution-environment gen2 \
  --set-env-vars "OXIGRAPH_URL=" \
  --project "${PROJECT_ID}"

echo
echo "Service URL:"
gcloud run services describe "${SERVICE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --format='value(status.url)'

echo
echo "To stop all ongoing Cloud Run charges for this app:"
echo "  gcloud run services delete ${SERVICE} --region=${REGION} --project=${PROJECT_ID}"
echo "Optional image cleanup:"
echo "  gcloud container images delete ${IMAGE} --quiet"
