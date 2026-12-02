# Monitor del Tercer Impacto

Dashboard recreativo sin afiliación oficial. No es asesoría financiera ni estima probabilidades de crisis.

## Publicar sin instalar nada
1. Crea una cuenta GitHub y un repositorio público vacío llamado `tercer-impacto` (rama `main`).
2. Descomprime el ZIP. Sube todo el contenido de la carpeta del proyecto (no la carpeta contenedora) a la raíz del repositorio. **Incluye `.github/workflows/update.yml`**, que puede estar oculto en Finder (Cmd+Shift+.). Si la carga web no lo incluye, crea este archivo en GitHub mediante Add file > Create new file, con ese nombre completo y pega el contenido.
3. En Settings > Pages > Build and deployment > Source selecciona **GitHub Actions**. No selecciones Deploy from a branch.
4. En Actions, abre «Actualizar y publicar MAGI» > Run workflow > main > Run workflow. Si no aparece, verifica que el archivo esté en `.github/workflows/update.yml` y que Actions esté habilitado en Settings > Actions.
5. Abre Settings > Pages o el enlace de la ejecución exitosa. La URL será `https://TU-USUARIO.github.io/tercer-impacto/`. El sitio es público para cualquiera con el enlace.

No requiere API key. Actualiza a los 17 minutos de cada hora UTC; GitHub puede retrasar o saltar ejecuciones y desactiva workflows programados en repositorios públicos inactivos durante 60 días. Si pasa, reactivar desde Actions. No se guardan históricos en el repo: se genera y despliega el JSON como artefacto de Pages.

## Probar en Mac
En Terminal, escribe `cd ` y arrastra la carpeta descomprimida; pulsa Enter. Ejecuta `python3 -m http.server 8000 --bind 127.0.0.1 --directory site` y abre http://127.0.0.1:8000. Para solicitar datos reales localmente: desde la carpeta raíz ejecuta `python3 update_data.py`. Para pruebas con datos ficticios, pulsa Modo simulación. El JSON inicial contiene datos ausentes, no valores inventados.

## Fuentes y fallos
OFR FSI (CSV), Treasury XML, Fed H.4.1 HTML y BLS API v1. No se utiliza FRED ni datos propietarios sin licencia. Los índices calculados por el OFR son atribuidos a dicha institución. Si una fuente cambia de formato o bloquea una solicitud, se marca como no disponible; si falta cualquiera de las seis señales puntuables, no se publica índice numérico. Revisa advertencias en el paso `python update_data.py` de Actions. No se ha comprobado el acceso HTTP en el entorno de generación; validar primera ejecución. `python3 -m unittest test_update` prueba parsers con fixtures simuladas. Umbrales heurísticos no calibrados históricamente; el método y los límites de antigüedad se documentan en el sitio.

## Campo AT (v1.1)
- Cuenta con 2FA y códigos de recuperación guardados. En Settings > Actions > General, mantener los permisos predeterminados de solo lectura y no permitir que Actions apruebe pull requests. No se requieren secrets ni tokens personales.
- Separa recopilación y despliegue; acciones fijadas a SHA, no persiste credenciales de checkout. Dependabot propone revisiones semanales; revisarlas antes de fusionar.
- CSP mediante meta, JS y CSS locales, enlaces y metadatos de indicadores predefinidos, validación JSON y rechazo de datos inválidos. CSP no protege contra un repositorio comprometido; GitHub Pages no permite configurar todas las cabeceras HTTP desde este proyecto.
- En Settings > Pages, activar Enforce HTTPS cuando esté disponible. En Settings > Environments > github-pages, limitar a main si la interfaz lo permite.
- El workflow no se ejecuta por push; ejecutarlo manualmente tras configurar Pages y tras cambios de código. No requiere instalar Python para publicar (runner alojado por GitHub).
- Descargas de fuentes HTTPS autorizadas limitadas a 25 MiB por respuesta. Fuentes y despliegue real pendientes de prueba; sin auditoría profesional.
