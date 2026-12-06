# Piloto con nóminas reales en Google Cloud Run

`Dockerfile.pilot` (`app.pilot`) es la app completa detrás de una sola clave de acceso. El operador sube el Excel del día y la app ubica cada recogida, calcula los grupos y descarga la planilla.

- **Clave de acceso:** `NOVARA_GEO_TOKEN`, guardada en Secret Manager. Toda ruta `/api/*` excepto `/api/health` exige `Authorization: Bearer <clave>`. Compártela por un canal privado.
- **Proveedor externo:** `NOVARA_ORS_API_KEY` (HeiGIT), también en Secret Manager, nunca en Git. A HeiGIT solo viajan la dirección, la comuna y las coordenadas, nunca nombres ni teléfonos.
- **Ubicación automática:** primero la dirección exacta. Si no aparece en la comuna correcta, el centro de la comuna. Cada aprobación queda marcada con uno de los dos motivos.
- **Al iniciar:** si la base está vacía se crean los terminales Los Sauces y Lo Blanco, la base Los Sauces, tres vans con hasta tres viajes y 20 s de búsqueda.
- **Recursos:** 1 CPU y 2 GiB. Con 1 CPU y `NOVARA_SOLVER_WORKERS=4` un día real quedó sin pasajeros sin asignar; con 0,5 CPU quedó uno.
- **Una sola instancia:** la base es SQLite, así que `--max-instances 1`.
- **Datos:** el disco de Cloud Run vive en memoria. Se borra con cada deploy, reinicio o apagado de la instancia. Con `--min-instances 1` la instancia no se apaga por inactividad mientras dure el piloto.
- **Subida a Cloud Build:** `.gcloudignore` deja fuera `data/`, planillas, bases locales, `.env` y claves; las nóminas reales nunca salen del equipo.
- **Región:** `southamerica-west1` (Santiago).

## Una sola vez

```sh
brew install --cask google-cloud-sdk
gcloud auth login
gcloud config set project <ID_DEL_PROYECTO>
gcloud config set run/region southamerica-west1
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com
gcloud artifacts repositories create novara --repository-format=docker \
  --location=southamerica-west1
```

Secretos (la clave de acceso se genera al azar y la de HeiGIT se escribe sin que se vea):

```sh
openssl rand -base64 48 | tr -d '\n' | gcloud secrets create novara-access-key --data-file=-
read -rs "ORS?Clave HeiGIT: " && printf %s "$ORS" | gcloud secrets create novara-ors-key --data-file=-; unset ORS
```

Cuenta de servicio que solo puede leer esos dos secretos:

```sh
gcloud iam service-accounts create novara-piloto --display-name="Novara piloto"
SA=novara-piloto@$(gcloud config get-value project).iam.gserviceaccount.com
for s in novara-access-key novara-ors-key; do
  gcloud secrets add-iam-policy-binding $s --member=serviceAccount:$SA \
    --role=roles/secretmanager.secretAccessor
done
```

## Construir y desplegar (cada versión)

Desde la raíz del repositorio:

```sh
SA=novara-piloto@$(gcloud config get-value project).iam.gserviceaccount.com
IMAGE=southamerica-west1-docker.pkg.dev/$(gcloud config get-value project)/novara/piloto:$(git rev-parse --short HEAD)
gcloud builds submit --config deploy/cloudrun/cloudbuild.yaml --substitutions=_IMAGE=$IMAGE
gcloud run deploy novara-piloto --image $IMAGE --service-account $SA \
  --allow-unauthenticated --port 10000 --cpu 1 --memory 2Gi --concurrency 20 \
  --min-instances 1 --max-instances 1 --timeout 300 \
  --set-env-vars NOVARA_GEO_EXTERNAL_AUTHORIZED=1,NOVARA_SOLVER_WORKERS=4 \
  --set-secrets NOVARA_GEO_TOKEN=novara-access-key:latest,NOVARA_ORS_API_KEY=novara-ors-key:latest
```

`--allow-unauthenticated` solo abre la página; la API sigue exigiendo la clave.

## Después del deploy

```sh
gcloud run services describe novara-piloto --format='value(status.url)'   # URL a compartir
curl -s "$(gcloud run services describe novara-piloto --format='value(status.url)')/health"
gcloud secrets versions access latest --secret novara-access-key | pbcopy  # copia la clave sin mostrarla
```

- **Mapa:** registra el dominio `*.run.app` del servicio en el panel gratuito de Stadia Maps (Manage Properties → Authentication Configuration). Sin eso, las calles del mapa no cargan fuera de `localhost`.
- **Logs:** `gcloud run services logs read novara-piloto --limit 50`.

## Pausar o terminar el piloto

```sh
gcloud run services update novara-piloto --min-instances 0   # deja de cobrar el tiempo inactivo
gcloud run services delete novara-piloto                     # borra el servicio
```

Para cambiar la clave de acceso, crea una versión nueva del secreto y vuelve a desplegar:

```sh
openssl rand -base64 48 | tr -d '\n' | gcloud secrets versions add novara-access-key --data-file=-
```

## Prueba local

```sh
docker build -f Dockerfile.pilot -t novara-routeops:pilot .
umask 077; openssl rand -base64 32 > .pilot-key   # fuera de Git
docker run --rm --cpus=1 -p 127.0.0.1:10010:10000 \
  -e NOVARA_GEO_TOKEN="$(cat .pilot-key)" -e NOVARA_ORS_API_KEY \
  -e NOVARA_GEO_EXTERNAL_AUTHORIZED=1 -e NOVARA_SOLVER_WORKERS=4 novara-routeops:pilot
```
