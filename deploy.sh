#!/bin/bash
# Se debe validar el parametro que indique el namespace donde se desplegara.
if [ -z "$1" ]; then
  echo "Error: Se debe especificar el namespace como primer argumento."
  exit 1
fi
NAMESPACE=$1
# Retorna error si el namespace no existe.
if ! oc get namespace $NAMESPACE >/dev/null 2>&1; then
  echo "Error: El namespace '$NAMESPACE' no existe."
  exit 1
fi

# Validar el nombre del cliente a crear según parámetros
if [ -z "$2" ]; then
  echo "Error: Se debe especificar el nombre del cliente como segundo argumento."
  exit 1
fi
CLIENT_NAME=$2

echo "Construyendo la imagen del contenedor..."
podman build . -t default-route-openshift-image-registry.apps.ocpprd.claro.co/$NAMESPACE/mcp-generic-client
if [ $? -ne 0 ]; then
  echo "Error al construir la imagen del contenedor"
  exit 1
else
  echo "Imagen del contenedor construida correctamente"
fi
echo "Subiendo la imagen al registro de OpenShift..."
podman push default-route-openshift-image-registry.apps.ocpprd.claro.co/$NAMESPACE/mcp-generic-client
if [ $? -eq 125 ]; then
  echo "Error al subir la imagen al registro de OpenShift"
    echo "Intentando iniciar sesión en el registro de OpenShift..."
  podman login -u xx -p $(oc whoami -t) default-route-openshift-image-registry.apps.ocpprd.claro.co
  podman push default-route-openshift-image-registry.apps.ocpprd.claro.co/$NAMESPACE/mcp-generic-client
  if [ $? -ne 0 ]; then
    echo "Error al subir la imagen al registro de OpenShift despues de loguearse"
    exit 1
  fi
fi
echo "Reiniciando el despliegue del cliente MCP en OpenShift..."
# Crea o actualiza el configMap llamado mcp-client-linux con el contenido de los archivos en el directorio config/
oc create configmap mcp-client-$CLIENT_NAME --from-file=config/ -n $NAMESPACE --dry-run=client -o yaml | oc apply -f -
echo Ejecutando: oc apply -f deploy/$CLIENT_NAME.yaml -n $NAMESPACE
oc apply -f deploy/$CLIENT_NAME.yaml -n $NAMESPACE
if [ $? -ne 0 ]; then
  echo "Error al reiniciar el despliegue del cliente MCP en OpenShift"
  exit 1
else
  echo "Despliegue del cliente MCP reiniciado correctamente"
fi
exit 0

# Actualizar el configMap cm-poc-asistencia del namespace nm-mcp con el contenido del archivo poc_asistente.py
# oc create configmap cm-poc-asistencia --from-file=poc_asistente.py -n nm-mcp --dry-run=client -o yaml | oc apply -f -