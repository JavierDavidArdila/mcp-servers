# Resumen de Variables de Entorno por Archivo

## 📋 Variables usadas por `azure_openai_mcp_manager.py`

### 🔐 Credenciales Azure OpenAI
```bash
PROJECT_ENDPOINT                    # Endpoint principal
AZURE_AI_API_KEY                   # API Key principal
AZURE_DEPLOYMENT_NAME              # Deployment principal
AZURE_API_VERSION                  # Versión API principal

# Variables de compatibilidad/fallback
AZURE_OPENAI_ENDPOINT              # Fallback para PROJECT_ENDPOINT
AZURE_OPENAI_API_KEY               # Fallback para AZURE_AI_API_KEY
AZURE_OPENAI_DEPLOYMENT_NAME       # Fallback para AZURE_DEPLOYMENT_NAME
AZURE_OPENAI_API_VERSION           # Fallback para AZURE_API_VERSION
```

### 🎛️ Parámetros del Modelo
```bash
AZURE_AI_TEMPERATURE               # Creatividad (0.0-2.0)
AZURE_AI_MAX_TOKENS                # Límite de tokens
AZURE_AI_TOP_P                     # Diversidad (0.0-1.0)
AZURE_AI_FREQUENCY_PENALTY         # Penalización frecuencia (-2.0 a 2.0)
AZURE_AI_PRESENCE_PENALTY          # Penalización presencia (-2.0 a 2.0)
```

### 🤖 Configuración del Agente
```bash
AZURE_AI_SYSTEM_PROMPT             # Prompt del sistema
```

### 🔄 Reintentos
```bash
AZURE_AI_RETRY_ATTEMPTS            # Número de reintentos
AZURE_AI_RETRY_DELAY               # Delay entre reintentos
```

### 🌊 Streaming
```bash
AZURE_AI_ENABLE_STREAMING          # Habilitar streaming
```

### 🛡️ Seguridad
```bash
AZURE_AI_MAX_PROMPT_LENGTH         # Longitud máxima prompt
AZURE_AI_ENABLE_CONTENT_FILTER     # Filtro de contenido
AZURE_AI_CONTEXT_WINDOW            # Ventana de contexto
AZURE_AI_PRESERVE_CONVERSATION     # Preservar conversación
AZURE_AI_STOP_SEQUENCES            # Secuencias de parada
```

### 📊 Logging
```bash
AZURE_AI_LOG_REQUESTS              # Registrar peticiones
AZURE_AI_LOG_RESPONSES             # Registrar respuestas
AZURE_AI_LOG_TOKEN_USAGE           # Registrar uso tokens
```

### 💾 Cache
```bash
AZURE_AI_ENABLE_CACHE              # Habilitar cache
AZURE_AI_CACHE_TTL                 # TTL del cache
```

### 🛠️ MCP
```bash
MCP_SERVER_PATH                    # Ruta servidor MCP
MCP_SCRIPT                         # Script a ejecutar
```

### ⏱️ Timeouts MCP
```bash
MCP_CLIENT_INIT_TIMEOUT            # Timeout inicialización
MCP_STATUS_CHECK_TIMEOUT           # Timeout verificación estado
MCP_THREAD_CLIENT_TIMEOUT          # Timeout cliente thread
MCP_COMMAND_EXEC_TIMEOUT           # Timeout ejecución comando
MCP_THREAD_TOTAL_TIMEOUT           # Timeout total thread
MCP_VERSION_CHECK_TIMEOUT          # Timeout verificación versión
MCP_CONNECTION_RETRY_TIMEOUT       # Timeout reintento conexión
MCP_SERVER_STARTUP_TIMEOUT         # Timeout inicio servidor
MCP_CLEANUP_TIMEOUT                # Timeout limpieza
```

### 🔄 Reintentos MCP
```bash
MCP_MAX_RETRIES                    # Máximo reintentos
MCP_RETRY_DELAY                    # Delay reintentos
```

### 📈 Monitoreo
```bash
MCP_LOG_LEVEL                      # Nivel logging
MCP_DETAILED_LOGGING               # Logging detallado
MCP_ENABLE_STATISTICS              # Habilitar estadísticas
MCP_STATS_INTERVAL                 # Intervalo estadísticas
```

---

## 📋 Variables usadas por `simple_server.py`

### 🌐 Servidor
```bash
HOST                               # Host del servidor
PORT                               # Puerto del servidor
MODEL                              # Modelo (para identificación)
```

### 🔧 Configuración
```bash
IS_AZURE                          # Determina qué gestor usar
LOG_LEVEL                         # Nivel de logging
```

### 🎨 Interfaz Web
```bash
TITLE                             # Título aplicación
DESCRIPTION                       # Descripción interfaz
PLACEHOLDER                       # Placeholder entrada
```

### 🐳 Docker
```bash
DOCKER_ENV                        # Indica entorno Docker
```

---

## ✅ Variables OBLIGATORIAS (Mínimas)

### Para Azure OpenAI:
```bash
PROJECT_ENDPOINT=https://tu-recurso.openai.azure.com/
AZURE_AI_API_KEY=tu-api-key-aqui
AZURE_DEPLOYMENT_NAME=gpt-4o
```

### Para el Servidor:
```bash
HOST=0.0.0.0
PORT=8000
IS_AZURE=true
```

### Para MCP:
```bash
MCP_SERVER_PATH=/app
MCP_SCRIPT=poc_users.py
```

---

## ⚠️ Notas Importantes

1. **Variables con fallback**: El código busca primero las variables principales (PROJECT_ENDPOINT) y si no existen, usa las de fallback (AZURE_OPENAI_ENDPOINT)

2. **Variables sensibles**: Solo las API Keys y passwords son sensibles, el resto pueden ir en ConfigMap

3. **Variables por defecto**: Si no se especifican, el código usa valores por defecto razonables

4. **Variables inexistentes**: `AZURE_AGENT_INSTRUCTIONS` no existe en el código actual