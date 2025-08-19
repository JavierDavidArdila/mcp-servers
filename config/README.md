# Configuración de Variables de Entorno

Este directorio contiene archivos de configuración con todas las variables de entorno necesarias para configurar el servidor MCP.

## 📁 Archivos de Configuración

### `simple_server.env`
Configuración para el servidor FastAPI principal (`simple_server.py`):
- Configuración del servidor HTTP
- Configuración de logging  
- Parámetros MCP y timeouts
- Configuración de la interfaz web

### `azureai_openai_mcp_manager.env`
Configuración para el gestor Azure AI Agents (`azureai_openai_mcp_manager.py`):
- Credenciales de Azure OpenAI
- Parámetros del modelo (temperatura, tokens, etc.)
- Configuración de seguridad y cache
- Configuración de base de datos PostgreSQL

## 🚀 Uso en OpenShift

### Paso 1: Configurar Variables Sensibles como Secrets
```bash
# Crear secret con credenciales Azure OpenAI
oc create secret generic azure-openai-secrets \
  --from-literal=AZURE_AI_API_KEY="tu-api-key" \
  --from-literal=POSTGRES_PASSWORD="tu-password"
```

### Paso 2: Configurar Variables No Sensibles como ConfigMap
```bash
# Crear configmap con configuraciones generales
oc create configmap mcp-config \
  --from-literal=PROJECT_ENDPOINT="https://tu-recurso.openai.azure.com/" \
  --from-literal=AZURE_DEPLOYMENT_NAME="gpt-4o" \
  --from-literal=AZURE_AI_TEMPERATURE="0.7" \
  --from-literal=PORT="8000" \
  --from-literal=LOG_LEVEL="INFO"
```

### Paso 3: Referenciar en Deployment
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mcp-client-linux
spec:
  template:
    spec:
      containers:
      - name: mcp-client
        env:
        # Desde ConfigMap
        - name: PROJECT_ENDPOINT
          valueFrom:
            configMapKeyRef:
              name: mcp-config
              key: PROJECT_ENDPOINT
        # Desde Secret
        - name: AZURE_AI_API_KEY
          valueFrom:
            secretKeyRef:
              name: azure-openai-secrets
              key: AZURE_AI_API_KEY
```

## 🧪 Uso en Desarrollo Local

### Opción 1: Archivo .env en la raíz
```bash
# Copiar configuraciones y modificar valores
cp config/simple_server.env .env
cp config/azureai_openai_mcp_manager.env .env.azure

# Editar archivos con valores reales
nano .env
nano .env.azure
```

### Opción 2: Variables de Entorno del Sistema
```bash
# Exportar variables necesarias
export PROJECT_ENDPOINT="https://tu-recurso.openai.azure.com/"
export AZURE_AI_API_KEY="tu-api-key"
export AZURE_DEPLOYMENT_NAME="gpt-4o"
```

## 🎛️ Configuraciones Importantes

### Parámetros del Modelo
- `AZURE_AI_TEMPERATURE`: 0.1 (preciso) → 1.5 (creativo)
- `AZURE_AI_MAX_TOKENS`: Límite de respuesta (4096, 8192, etc.)
- `AZURE_AI_TOP_P`: Diversidad de respuestas (0.0-1.0)

### Timeouts y Performance
- `MCP_COMMAND_EXEC_TIMEOUT`: Tiempo máximo por comando
- `MCP_MAX_RETRIES`: Reintentos en caso de fallo
- `AZURE_AI_ENABLE_CACHE`: Cache de respuestas

### Logging y Debugging  
- `LOG_LEVEL`: Nivel de logging (DEBUG, INFO, WARNING, ERROR)
- `MCP_DETAILED_LOGGING`: Logging detallado de operaciones MCP
- `AZURE_AI_LOG_REQUESTS`: Registrar peticiones a Azure

## ⚠️ Variables Críticas

### OBLIGATORIAS para Azure OpenAI
```bash
PROJECT_ENDPOINT=https://tu-recurso.openai.azure.com/
AZURE_AI_API_KEY=tu-api-key-aqui
AZURE_DEPLOYMENT_NAME=gpt-4o
```

### OBLIGATORIAS para PostgreSQL (si usa poc_users.py)
```bash
POSTGRES_HOST=postgres
POSTGRES_PASSWORD=tu-password
POSTGRES_DB=postgres
```

## 🔧 Solución de Problemas

### Error: "Rate Limit Excedido"
- Reducir frecuencia de peticiones
- Revisar límites en Azure Portal
- Considerar usar `AZURE_AI_ENABLE_CACHE=true`

### Error: "Conexión PostgreSQL"
- Verificar `POSTGRES_HOST` y credenciales
- Asegurar que el servicio PostgreSQL esté corriendo
- Revisar conectividad de red

### Error: "MCP Server Timeout"
- Aumentar `MCP_COMMAND_EXEC_TIMEOUT`
- Revisar `MCP_SERVER_PATH` y `MCP_SCRIPT`
- Verificar permisos de archivos

## 📋 Lista de Verificación

### Antes del Despliegue
- [ ] Configurar credenciales Azure OpenAI
- [ ] Revisar límites de tokens y temperatura  
- [ ] Configurar base de datos si es necesario
- [ ] Establecer timeouts apropiados
- [ ] Habilitar logging para troubleshooting

### Después del Despliegue
- [ ] Verificar logs de inicio
- [ ] Probar endpoint `/api/status`
- [ ] Confirmar conectividad con Azure OpenAI
- [ ] Validar respuestas del modelo

## 🔗 Referencias

- [Azure OpenAI Service Documentation](https://docs.microsoft.com/azure/cognitive-services/openai/)
- [OpenShift ConfigMaps y Secrets](https://docs.openshift.com/container-platform/4.12/applications/config-maps.html)
- [Model Context Protocol Specification](https://modelcontextprotocol.io/docs/)