# simple_server.py - Versión optimizada para Docker
import asyncio
import sys
import logging
import os
import threading
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from datetime import datetime
from typing import Optional
import uvicorn
import telegram

# Cargar variables de entorno desde archivo config/.env (unificado)
load_dotenv("config/.env")

# Configurar logging con manejo de errores para Docker
log_level = os.getenv("LOG_LEVEL", "INFO").upper()

# Configurar handlers de logging con manejo de errores
handlers = [logging.StreamHandler()]
try:
    # Intentar crear file handler solo si es posible
    file_handler = logging.FileHandler('server.log', encoding='utf-8')
    handlers.append(file_handler)
except Exception as e:
    print(f"Warning: No se pudo crear archivo de log: {e}")

logging.basicConfig(
    level=getattr(logging, log_level),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=handlers
)

# Logger principal
logger = logging.getLogger(__name__)

# Logger específico para requests con manejo de errores
request_logger = logging.getLogger('api_requests')
request_logger.setLevel(logging.INFO)

try:
    request_handler = logging.FileHandler('api_requests.log', encoding='utf-8')
    request_handler.setFormatter(
        logging.Formatter('%(asctime)s | %(levelname)s | %(message)s')
    )
    request_logger.addHandler(request_handler)
except Exception as e:
    logger.warning(f"No se pudo crear file handler para requests: {e}")

# Configuración
HOST = "0.0.0.0"
PORT = int(os.getenv("PORT"))
MODEL = os.getenv("MODEL")

# Crear app FastAPI
app = FastAPI(
    title="OpenShift MCP Server - Docker Optimized",
    description="API para gestión de OpenShift usando MCP (optimizado para Docker)",
    version="1.0.0"
)

# Configurar CORS para Docker
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especificar dominios específicos
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Modelos de datos
class CommandRequest(BaseModel):
    command: str
    session_id: Optional[str] = None

class CommandResponse(BaseModel):
    success: bool
    output: str
    timestamp: datetime
    execution_time: Optional[float] = None
    interaction_id: Optional[str] = None

class StatsResponse(BaseModel):
    total_commands: int
    successful_commands: int
    failed_commands: int
    success_rate: float
    uptime_seconds: float
    start_time: str
    model: str

# Importar MCP manager con manejo de errores
mcp_manager = None
mcp_error = None

try:
    if os.getenv("IS_AZURE"):
        logger.info("🔄 Importando MCPManager desde Azure OpenAI MCP Manager")
        from azure_mcp_manager import MCPManager
    else:
        logger.info("🔄 Importando MCPManager desde mcp_manager")
        from mcp_manager import MCPManager
    mcp_manager = MCPManager()
    logger.info(f"✅ MCPManager importado correctamente desde {MCPManager.__module__} con modelo {MODEL}")
except Exception as e:
    mcp_error = str(e)
    logger.error(f"❌ Error importando MCPManager: {e}")
    # No salir - permitir que el servidor funcione para debugging

# Middleware simplificado para evitar problemas en Docker
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = datetime.now()
    
    # Log request de forma más simple
    try:
        request_logger.info(
            f"REQUEST | {request.method} {request.url.path} | "
            f"Client: {getattr(request.client, 'host', 'unknown')}"
        )
    except Exception as log_error:
        logger.warning(f"Error logging request: {log_error}")
    
    # Procesar request con manejo de errores
    try:
        response = await call_next(request)
        
        # Calcular tiempo de procesamiento
        process_time = (datetime.now() - start_time).total_seconds()
        
        # Log response
        try:
            request_logger.info(
                f"RESPONSE | {request.method} {request.url.path} | "
                f"Status: {response.status_code} | Duration: {process_time:.3f}s"
            )
        except Exception as log_error:
            logger.warning(f"Error logging response: {log_error}")
        
        return response
        
    except Exception as e:
        # Manejo de errores para evitar "No response returned"
        logger.error(f"Error procesando request: {e}")
        
        return JSONResponse(
            status_code=500,
            content={
                "error": "Error interno del servidor",
                "detail": str(e),
                "timestamp": datetime.now().isoformat()
            }
        )

@app.get("/")
async def root():
    """Endpoint de bienvenida con información de debugging"""
    logger.info("📋 Endpoint raíz accedido")
    
    status = "not_available"
    if mcp_manager:
        try:
            status = await mcp_manager.get_status()
        except Exception as e:
            logger.error(f"Error obteniendo estado MCP: {e}")
    
    # Información de debugging útil para Docker
    debug_info = {
        "python_version": sys.version.split()[0],
        "working_directory": os.getcwd(),
        "mcp_manager_loaded": mcp_manager is not None,
        "mcp_error": mcp_error,
        "environment_vars": {
            "HOST": HOST,
            "PORT": PORT,
            "MODEL": MODEL,
            "MCP_SERVER_PATH": os.getenv("MCP_SERVER_PATH"),
            "MCP_SCRIPT": os.getenv("MCP_SCRIPT")
        }
    }
    
    return {
        "message": "OpenShift MCP Server - Docker Optimized",
        "status": "running",
        "mcp_available": mcp_manager is not None,
        "mcp_status": status,
        "timestamp": datetime.now().isoformat(),
        "logging": {
            "server_log": "server.log (si es posible escribir)",
            "requests_log": "api_requests.log (si es posible escribir)", 
            "agent_log": "mcp_agent_interactions.log (si es posible escribir)"
        },
        "debug": debug_info
    }

@app.get("/health")
async def health():
    """Health check optimizado para Docker"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "mcp_available": mcp_manager is not None
    }

@app.get("/api/status")
async def get_status():
    """Estado del servidor con información extendida para Docker"""
    logger.info("📊 Verificando estado del sistema")
    
    mcp_status = "not_available"
    
    if mcp_manager:
        try:
            mcp_status = await mcp_manager.get_status()
            logger.info(f"Estado MCP obtenido: {mcp_status}")
        except Exception as e:
            logger.error(f"Error obteniendo estado MCP: {e}")
            mcp_status = "error"
    elif mcp_error:
        mcp_status = f"load_error: {mcp_error}"
    
    return {
        "server": "running",
        "mcp": mcp_status,
        "model": MODEL,
        "timestamp": datetime.now().isoformat(),
        "available_tools": 0,
        "docker_env": bool(os.getenv("DOCKER_ENV")),
        "mcp_manager_loaded": mcp_manager is not None,
        "python_path": sys.executable
    }

@app.get("/api/stats", response_model=StatsResponse)
async def get_statistics():
    """Obtener estadísticas de uso del agente"""
    
    if not mcp_manager:
        # Devolver estadísticas vacías si MCP no está disponible
        return StatsResponse(
            total_commands=0,
            successful_commands=0,
            failed_commands=0,
            success_rate=0.0,
            uptime_seconds=0.0,
            start_time=datetime.now().isoformat(),
            model=MODEL
        )
    
    try:
        stats = mcp_manager.get_statistics()
        logger.info(f"📈 Estadísticas solicitadas: {stats}")
        return StatsResponse(**stats)
        
    except Exception as e:
        logger.error(f"❌ Error obteniendo estadísticas: {e}")
        # Devolver estadísticas de error en lugar de 500
        return StatsResponse(
            total_commands=0,
            successful_commands=0,
            failed_commands=0,
            success_rate=0.0,
            uptime_seconds=0.0,
            start_time=datetime.now().isoformat(),
            model=MODEL
        )

@app.get("/api/logs")
async def get_logs(log_type: str = "server", lines: int = 50):
    """Obtener logs del sistema con manejo de errores para Docker"""
    
    log_files = {
        "server": "server.log",
        "requests": "api_requests.log",
        "agent": "mcp_agent_interactions.log"
    }
    
    if log_type not in log_files:
        raise HTTPException(
            status_code=400, 
            detail=f"Tipo de log inválido. Disponibles: {list(log_files.keys())}"
        )
    
    log_file = log_files[log_type]
    
    try:
        if not os.path.exists(log_file):
            return {
                "log_type": log_type,
                "lines": [],
                "message": f"Archivo de log {log_file} no existe aún (normal en Docker)",
                "total_lines": 0,
                "showing_lines": 0
            }
        
        with open(log_file, 'r', encoding='utf-8') as f:
            all_lines = f.readlines()
            recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
        
        logger.info(f"📄 Logs solicitados: {log_type}, {len(recent_lines)} líneas")
        
        return {
            "log_type": log_type,
            "lines": [line.strip() for line in recent_lines],
            "total_lines": len(all_lines),
            "showing_lines": len(recent_lines)
        }
        
    except Exception as e:
        logger.error(f"❌ Error leyendo logs: {e}")
        return {
            "log_type": log_type,
            "lines": [f"Error leyendo archivo: {str(e)}"],
            "message": "Error accediendo al archivo de log",
            "total_lines": 0,
            "showing_lines": 1
        }

@app.post("/api/event", response_model=CommandResponse)
async def create_event(request: CommandRequest, http_request: Request):
    interaction_id=f"cmd_{datetime.now().strftime('%H%M%S')}"
    async def execute_command_safe():
        try:
            result = await f_execute_command(request, http_request)
            logger.info(f"✅ Evento diagnosticado: {request.command}")
            telegram.send_message(f"Evento: {interaction_id}\nDescripción: {request.command}\nHora: {datetime.now().isoformat()}\n\nResultado: {result.output}")
        except Exception as e:
            logger.error(f"❌ Error creando evento: {e}")
            return CommandResponse(
                success=False,
                output=str(e),
                timestamp=datetime.now(),
                interaction_id=interaction_id
            )

    """Crear un nuevo evento en el sistema"""
    if not mcp_manager:
        error_msg = "❌ MCP Manager no disponible."
        logger.error(error_msg)
        return CommandResponse(
            success=False,
            output=error_msg,
            timestamp=datetime.now()
        )

    try:
        logger.info(f"✅ Evento creado: {request.command}")
        # Ejecutar tarea asíncrona para evitar bloqueos
        thread = threading.Thread(target=asyncio.run, args=(execute_command_safe(),))
        thread.start()
        return CommandResponse(
            success=True,
            output="Evento creado exitosamente",
            timestamp=datetime.now(),
            interaction_id=interaction_id
        )

    except Exception as e:
        logger.error(f"❌ Error creando evento: {e}")
        return CommandResponse(
            success=False,
            output=str(e),
            timestamp=datetime.now()
        )

@app.post("/api/execute", response_model=CommandResponse)
async def execute_command(request: CommandRequest, http_request: Request):
    return await f_execute_command(request, http_request)

async def f_execute_command(request: CommandRequest, http_request: Request = None):
    """Ejecutar comando via MCP con manejo optimizado para Docker y contexto de sesión"""
    
    # Obtener IP del cliente
    client_ip = getattr(http_request.client, 'host', None) if http_request and http_request.client else None
    
    # Log de request
    logger.info(f"🚀 Comando recibido: {request.command[:100]}... | Cliente: {client_ip}")
    request_logger.info(f"EXECUTE_REQUEST | Command: {request.command} | Client: {client_ip}")
    
    if not mcp_manager:
        error_msg = f"❌ MCP Manager no disponible.\n\nError de carga: {mcp_error}\n\n💡 Verifica los logs del contenedor:\ndocker logs <container_id>"
        logger.error(error_msg)
        request_logger.error(f"EXECUTE_ERROR | MCP Manager no disponible: {mcp_error}")
        
        return CommandResponse(
            success=False,
            output=error_msg,
            timestamp=datetime.now()
        )
    
    start_time = datetime.now()
    
    try:
        # Ejecutar comando via MCP Manager con timeout más estricto para Docker
        result = await asyncio.wait_for(
            mcp_manager.execute_command(request.command, client_ip, request.session_id), 
            timeout=60  # Timeout de 60 segundos para Docker
        )
        
        execution_time = (datetime.now() - start_time).total_seconds()
        
        logger.info(f"✅ Comando ejecutado exitosamente en {execution_time:.2f}s")
        request_logger.info(f"EXECUTE_SUCCESS | Duration: {execution_time:.2f}s | Result length: {len(result)}")
        
        return CommandResponse(
            success=True,
            output=result,
            timestamp=datetime.now(),
            execution_time=execution_time,
            interaction_id=f"cmd_{datetime.now().strftime('%H%M%S')}"
        )
        
    except asyncio.TimeoutError:
        execution_time = (datetime.now() - start_time).total_seconds()
        error_msg = f"⏱️ Timeout después de 60 segundos.\n\nEl comando tardó demasiado en ejecutarse.\nEsto puede ser normal en Docker para comandos complejos."
        
        logger.warning(f"⏱️ Timeout ejecutando comando después de {execution_time:.2f}s")
        request_logger.warning(f"EXECUTE_TIMEOUT | Duration: {execution_time:.2f}s")
        
        return CommandResponse(
            success=False,
            output=error_msg,
            timestamp=datetime.now(),
            execution_time=execution_time
        )
        
    except Exception as e:
        execution_time = (datetime.now() - start_time).total_seconds()
        error_msg = str(e)
        
        # Manejo específico para errores de Rate Limiting (429)
        if "429" in error_msg or "Too Many Requests" in error_msg:
            friendly_error = "⚠️ **Rate Limit de Azure OpenAI Excedido**\n\n" + \
                           "El servicio de Azure OpenAI está recibiendo demasiadas peticiones.\n" + \
                           "• **Causa:** Límite de 10 requests/minuto superado\n" + \
                           "• **Solución:** Espera unos segundos e intenta nuevamente\n" + \
                           "• **Automático:** El sistema reintentará en 15 segundos\n\n" + \
                           "💡 **Sugerencia:** Para consultas frecuentes, espera entre peticiones."
            
            logger.warning(f"⚠️ Rate limit Azure OpenAI: {error_msg}")
            request_logger.warning(f"RATE_LIMIT | Duration: {execution_time:.2f}s | Error: {error_msg}")
            
            return CommandResponse(
                success=False,
                output=friendly_error,
                timestamp=datetime.now(),
                execution_time=execution_time
            )
        
        # Manejo de otros errores
        logger.error(f"❌ Error ejecutando comando: {error_msg}")
        request_logger.error(f"EXECUTE_ERROR | Duration: {execution_time:.2f}s | Error: {error_msg}")
        
        return CommandResponse(
            success=False,
            output=f"❌ Error: {error_msg}\n\n💡 Verifica:\n- Logs del contenedor: docker logs <container_id>\n- Estado de MCP: /api/status\n- Configuración: Variables de entorno",
            timestamp=datetime.now(),
            execution_time=execution_time
        )

# Servir interfaz web
@app.get("/ui")
async def get_ui():
    """Servir la interfaz web"""
    try:
        if os.path.exists("index.html"):
            # Busca etiquetas en el HTML y las reemplaza con variables de entorno
            with open("index.html", "r", encoding="utf-8") as f:
                content = f.read()
                
                # Definir las variables de entorno con valores por defecto
                env_variables = {
                    "TITLE": os.getenv("TITLE", "OpenShift MCP Server"),
                    "DESCRIPTION": os.getenv("DESCRIPTION", "Bienvenido al servidor MCP para OpenShift usando lenguaje natural. Usa las pestañas para ver logs en tiempo real y estadísticas de uso."),
                    "PLACEHOLDER": os.getenv("PLACEHOLDER", "Escribe tu comando de OpenShift aquí..."),
                    "CONTROLS": os.getenv("CONTROLS", "flex"),
                    "WELCOME_MESSAGE": os.getenv("WELCOME_MESSAGE", "¡Bienvenido al servidor MCP para OpenShift!")
                }
                
                # Reemplazar todas las variables
                for key, value in env_variables.items():
                    content = content.replace(f"{{{{{key}}}}}", value)
                
            logger.info("🌐 Interfaz web servida correctamente")
            return HTMLResponse(content=content, status_code=200)
        else:
            return JSONResponse({
                "message": "Interfaz web no encontrada",
                "detail": "El archivo index.html no existe en el contenedor",
                "available_endpoints": [
                    "GET /",
                    "GET /health", 
                    "GET /api/status",
                    "GET /api/stats",
                    "GET /api/logs",
                    "POST /api/execute"
                ]
            })
    except Exception as e:
        return JSONResponse({
            "error": f"Error sirviendo interfaz: {str(e)}",
            "timestamp": datetime.now().isoformat()
        })

# Endpoint de debugging específico para Docker
@app.get("/api/debug")
async def debug_info():
    """Información completa de debugging para Docker"""
    
    # Recopilar información del sistema
    debug_data = {
        "system": {
            "python_version": sys.version,
            "working_directory": os.getcwd(),
            "platform": sys.platform,
            "executable": sys.executable
        },
        "environment": {
            "HOST": HOST,
            "PORT": PORT,
            "MODEL": MODEL,
            "MCP_SERVER_PATH": os.getenv("MCP_SERVER_PATH"),
            "MCP_SCRIPT": os.getenv("MCP_SCRIPT"),
            "MCP_COMMAND": os.getenv("MCP_COMMAND"),
            "LOG_LEVEL": os.getenv("LOG_LEVEL")
        },
        "mcp": {
            "manager_loaded": mcp_manager is not None,
            "load_error": mcp_error,
            "status": None
        },
        "files": {},
        "docker": {
            "is_docker": os.path.exists("/.dockerenv"),
            "container_id": os.getenv("HOSTNAME", "unknown")
        }
    }
    
    # Verificar archivos importantes
    important_files = ["simple_server.py", "mcp_manager.py", "new-ocp-full.py", "index.html", "requirements.txt"]
    for file in important_files:
        debug_data["files"][file] = {
            "exists": os.path.exists(file),
            "size": os.path.getsize(file) if os.path.exists(file) else 0
        }
    
    # Verificar estado de MCP si está disponible
    if mcp_manager:
        try:
            debug_data["mcp"]["status"] = await mcp_manager.get_status()
        except Exception as e:
            debug_data["mcp"]["status"] = f"error: {str(e)}"
    
    # Listar directorio actual
    try:
        debug_data["directory_listing"] = os.listdir(".")
    except Exception as e:
        debug_data["directory_listing"] = f"error: {str(e)}"
    
    return debug_data

@app.get("/api/sessions")
async def get_sessions_info():
    """Obtener información de sesiones activas y contexto de conversación"""
    if not mcp_manager:
        return {
            "error": "MCP Manager no disponible",
            "sessions": {},
            "stats": {}
        }
    
    try:
        session_stats = mcp_manager.session_manager.get_session_stats()
        
        # Limpiar sesiones expiradas antes de mostrar estadísticas
        cleaned = mcp_manager.session_manager.cleanup_expired_sessions()
        if cleaned > 0:
            logger.info(f"🧹 Limpiadas {cleaned} sesiones expiradas al consultar /api/sessions")
            # Recalcular estadísticas después de la limpieza
            session_stats = mcp_manager.session_manager.get_session_stats()
        
        return {
            "status": "success",
            "timestamp": datetime.now().isoformat(),
            "sessions_stats": session_stats,
            "cleaned_sessions": cleaned,
            "description": "Sistema de contexto de conversación habilitado - mantiene historial de intercambios por sesión/IP"
        }
        
    except Exception as e:
        logger.error(f"❌ Error obteniendo información de sesiones: {e}")
        return {
            "error": f"Error obteniendo información de sesiones: {str(e)}",
            "status": "error",
            "timestamp": datetime.now().isoformat()
        }

# Manejo de errores global
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Manejo global de excepciones para Docker"""
    logger.error(f"Excepción no manejada: {exc} | Path: {request.url.path}")
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "Error interno del servidor",
            "detail": str(exc),
            "path": str(request.url.path),
            "timestamp": datetime.now().isoformat(),
            "help": "Verifica logs del contenedor: docker logs <container_id>"
        }
    )

if __name__ == "__main__":
    print("🐳 Iniciando Servidor Docker Optimizado...")
    print(f"📍 URL: http://{HOST}:{PORT}")
    print(f"📖 Docs: http://{HOST}:{PORT}/docs")
    print(f"🧠 Modelo: {MODEL}")
    print(f"🔧 Debug: http://{HOST}:{PORT}/api/debug")
    print(f"🏥 Health: http://{HOST}:{PORT}/health")
    
    # Log inicial del servidor
    logger.info("🐳 Iniciando servidor OpenShift MCP para Docker")
    logger.info(f"📋 Configuración: Host={HOST}, Port={PORT}, Model={MODEL}")
    logger.info(f"🔧 MCP Manager: {'✅ Cargado' if mcp_manager else f'❌ Error: {mcp_error}'}")
    
    uvicorn.run(
        "simple_server:app",
        host=HOST,
        port=PORT,
        reload=False,  # Disable reload en Docker
        log_level=log_level.lower(),
        access_log=True
    )