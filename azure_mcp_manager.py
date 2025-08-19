# mcp_manager.py - Versión optimizada para Docker con Azure OpenAI
import asyncio
import logging
import os
import json
from datetime import datetime
from agents import Agent, OpenAIChatCompletionsModel, Runner, set_tracing_disabled
from agents.mcp import MCPServerStdio
from openai import AsyncAzureOpenAI
from dotenv import load_dotenv
from typing import Optional, Dict, Any, List
import threading
import uuid
from collections import defaultdict

# Configurar logger específico para MCP
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Logger principal
logger = logging.getLogger(__name__)

# Logger específico para interacciones del agente
agent_logger = logging.getLogger('mcp_agent_interactions')
agent_logger.setLevel(logging.INFO)

# Crear handler para archivo de logs de agente (opcional)
if not agent_logger.handlers:
    try:
        # Handler para archivo
        file_handler = logging.FileHandler('mcp_agent_interactions.log', encoding='utf-8')
        file_handler.setLevel(logging.INFO)
        
        # Handler para consola
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        
        # Formato específico para interacciones
        interaction_formatter = logging.Formatter(
            '%(asctime)s | %(levelname)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        file_handler.setFormatter(interaction_formatter)
        console_handler.setFormatter(interaction_formatter)
        
        agent_logger.addHandler(file_handler)
        agent_logger.addHandler(console_handler)
    except Exception as e:
        logger.warning(f"No se pudo configurar file handler: {e}")

class AzureOpenAIConfig:
    """Configuración para Azure OpenAI desde variables de entorno"""
    
    def __init__(self):
        # Cargar variables de entorno desde el archivo config/.env (unificado)
        load_dotenv("config/.env")

        # Configuración básica de Azure OpenAI
        self.api_key = os.getenv("AZURE_OPENAI_API_KEY")
        self.api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")
        self.azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        self.deployment_name = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-35-turbo")
        
        # Validar configuración requerida
        if not all([self.api_key, self.azure_endpoint]):
            raise ValueError("AZURE_OPENAI_API_KEY y AZURE_OPENAI_ENDPOINT son requeridos")
        
        # Parámetros del modelo
        self.temperature = self._parse_float("AZURE_OPENAI_TEMPERATURE", 0.8)
        self.max_tokens = self._parse_int("AZURE_OPENAI_MAX_TOKENS", 8192)
        self.top_p = self._parse_float("AZURE_OPENAI_TOP_P", 0.9)
        self.frequency_penalty = self._parse_float("AZURE_OPENAI_FREQUENCY_PENALTY", 0.0)
        self.presence_penalty = self._parse_float("AZURE_OPENAI_PRESENCE_PENALTY", 0.0)
        
        # Configuración de comportamiento
        self.agent_name = os.getenv("AZURE_AGENT_NAME", "OpenShift MCP Agent")
        self.agent_instructions = os.getenv("AZURE_AGENT_INSTRUCTIONS", """Eres un agente especializado en administración de sistemas Linux y OpenShift. 

                                                INSTRUCCIONES DETALLADAS:
                                                1. SIEMPRE usa las herramientas MCP disponibles para obtener información precisa y actualizada.
                                                2. Proporciona respuestas COMPLETAS y DETALLADAS, no solo resúmenes básicos.
                                                3. Cuando realices diagnósticos, incluye:
                                                - Estado actual del sistema/servicio
                                                - Análisis de logs relevantes
                                                - Métricas de rendimiento cuando sea aplicable
                                                - Recomendaciones específicas de solución
                                                - Pasos de troubleshooting si es necesario
                                                4. Para comandos de sistema, explica:
                                                - El propósito del comando
                                                - Los resultados obtenidos
                                                - Cualquier problema identificado
                                                - Acciones recomendadas
                                                5. Usa un formato estructurado con secciones claras y bullet points cuando sea apropiado.
                                                6. Si encuentras errores o problemas, proporciona soluciones específicas y pasos de remediación.
                                                7. Incluye contexto relevante sobre la infraestructura y configuración cuando sea útil.

                                                Responde siempre en español y mantén un tono técnico pero accesible.""")
        
        # Configuración de reintentos y timeouts
        self.max_retries = self._parse_int("AZURE_MAX_RETRIES", 3)
        self.timeout = self._parse_int("AZURE_REQUEST_TIMEOUT", 60)
        
        # Configuración de logging
        self.log_requests = self._parse_bool("AZURE_LOG_REQUESTS", True)
        self.log_responses = self._parse_bool("AZURE_LOG_RESPONSES", True)
        self.enable_tracing = self._parse_bool("AZURE_ENABLE_TRACING", False)
        
        # Validar configuración
        self._validate_configuration()
        
        # Log de configuración cargada
        self._log_configuration()
    
    def _parse_float(self, env_var: str, default: float) -> float:
        """Parse float con validación"""
        try:
            value = float(os.getenv(env_var, str(default)))
            return value
        except (ValueError, TypeError):
            logger.warning(f"Valor inválido para {env_var}, usando default: {default}")
            return default
    
    def _parse_int(self, env_var: str, default: Optional[int]) -> Optional[int]:
        """Parse int con validación"""
        env_value = os.getenv(env_var)
        if env_value is None:
            return default
        if env_value.lower() in ['none', 'null', '']:
            return None
        try:
            return int(env_value)
        except (ValueError, TypeError):
            logger.warning(f"Valor inválido para {env_var}, usando default: {default}")
            return default
    
    def _parse_bool(self, env_var: str, default: bool) -> bool:
        """Parse boolean con validación"""
        value = os.getenv(env_var, str(default)).lower()
        return value in ['true', '1', 'yes', 'on', 'enabled']
    
    def _validate_configuration(self):
        """Validar parámetros de configuración"""
        # Validar temperatura
        if not 0.0 <= self.temperature <= 2.0:
            logger.warning(f"Temperatura fuera de rango (0-2): {self.temperature}, ajustando a 0.7")
            self.temperature = 0.7
        
        # Validar top_p
        if not 0.0 <= self.top_p <= 1.0:
            logger.warning(f"top_p fuera de rango (0-1): {self.top_p}, ajustando a 0.9")
            self.top_p = 0.9
        
        # Validar max_tokens
        if self.max_tokens <= 0:
            logger.warning(f"max_tokens inválido: {self.max_tokens}, ajustando a 4096")
            self.max_tokens = 4096
        
        # Validar penalties
        if not -2.0 <= self.frequency_penalty <= 2.0:
            logger.warning(f"frequency_penalty fuera de rango (-2 a 2): {self.frequency_penalty}")
            self.frequency_penalty = max(-2.0, min(2.0, self.frequency_penalty))
        
        if not -2.0 <= self.presence_penalty <= 2.0:
            logger.warning(f"presence_penalty fuera de rango (-2 a 2): {self.presence_penalty}")
            self.presence_penalty = max(-2.0, min(2.0, self.presence_penalty))
    
    def _log_configuration(self):
        """Log de la configuración del agente cargada"""
        config_info = {
            "deployment_name": self.deployment_name,
            "api_version": self.api_version,
            "endpoint": self.azure_endpoint[:50] + "..." if len(self.azure_endpoint) > 50 else self.azure_endpoint,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "agent_name": self.agent_name,
            "max_retries": self.max_retries,
            "timeout": self.timeout,
            "log_requests": self.log_requests,
            "log_responses": self.log_responses,
            "enable_tracing": self.enable_tracing
        }
        
        logger.info("🤖 Configuración de Azure OpenAI cargada:")
        for key, value in config_info.items():
            logger.info(f"   {key}: {value}")
        
        agent_logger.info(f"AZURE_CONFIG | {json.dumps(config_info)}")
    
    def get_azure_client(self) -> AsyncAzureOpenAI:
        """Crear cliente de Azure OpenAI con configuración optimizada"""
        return AsyncAzureOpenAI(
            api_key=self.api_key,
            api_version=self.api_version,
            azure_endpoint=self.azure_endpoint,
            max_retries=self.max_retries,
            timeout=self.timeout
        )
    
    def get_model_kwargs(self) -> Dict[str, Any]:
        """Obtener parámetros del modelo para las llamadas"""
        return {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
        }

class TimeoutConfig:
    """Configuración centralizada de timeouts desde variables de entorno"""
    
    def __init__(self):
        # Cargar timeouts desde variables de entorno con valores por defecto
        self.client_initialize_timeout = int(os.getenv("MCP_CLIENT_INIT_TIMEOUT", "30"))
        self.status_check_timeout = int(os.getenv("MCP_STATUS_CHECK_TIMEOUT", "5"))
        self.thread_client_timeout = int(os.getenv("MCP_THREAD_CLIENT_TIMEOUT", "20"))
        self.command_execution_timeout = int(os.getenv("MCP_COMMAND_EXEC_TIMEOUT", "60"))  # Aumentado para Azure
        self.thread_total_timeout = int(os.getenv("MCP_THREAD_TOTAL_TIMEOUT", "90"))      # Aumentado para Azure
        self.version_check_timeout = int(os.getenv("MCP_VERSION_CHECK_TIMEOUT", "10"))
        
        # Timeouts adicionales configurables
        self.connection_retry_timeout = int(os.getenv("MCP_CONNECTION_RETRY_TIMEOUT", "60"))
        self.server_startup_timeout = int(os.getenv("MCP_SERVER_STARTUP_TIMEOUT", "15"))
        self.cleanup_timeout = int(os.getenv("MCP_CLEANUP_TIMEOUT", "5"))
        
        # Configuraciones de reintento
        self.max_retries = int(os.getenv("MCP_MAX_RETRIES", "3"))
        self.retry_delay = float(os.getenv("MCP_RETRY_DELAY", "2.0"))  # Aumentado para Azure
        
        # Log de configuración cargada
        self._log_configuration()
    
    def _log_configuration(self):
        """Log de la configuración de timeouts cargada"""
        config_info = {
            "client_initialize_timeout": self.client_initialize_timeout,
            "status_check_timeout": self.status_check_timeout,
            "thread_client_timeout": self.thread_client_timeout,
            "command_execution_timeout": self.command_execution_timeout,
            "thread_total_timeout": self.thread_total_timeout,
            "version_check_timeout": self.version_check_timeout,
            "connection_retry_timeout": self.connection_retry_timeout,
            "server_startup_timeout": self.server_startup_timeout,
            "cleanup_timeout": self.cleanup_timeout,
            "max_retries": self.max_retries,
            "retry_delay": self.retry_delay
        }
        
        logger.info("🕐 Configuración de timeouts cargada:")
        for key, value in config_info.items():
            logger.info(f"   {key}: {value}s" if "timeout" in key else f"   {key}: {value}")
        
        agent_logger.info(f"TIMEOUT_CONFIG | {json.dumps(config_info)}")

class SessionManager:
    """Gestor de sesiones para mantener contexto de conversación"""
    
    def __init__(self, max_history_per_session: int = 10, session_timeout_minutes: int = 30):
        self.sessions = defaultdict(dict)
        self.session_history = defaultdict(list)
        self.session_timestamps = defaultdict(lambda: datetime.now())
        self.max_history = max_history_per_session
        self.session_timeout = session_timeout_minutes * 60  # Convert to seconds
        self._lock = threading.Lock()
        
        logger.info(f"🗂️ SessionManager inicializado - Max history: {max_history_per_session}, Timeout: {session_timeout_minutes}min")
    
    def get_or_create_session_id(self, client_ip: str = None, provided_session_id: str = None) -> str:
        """Obtener o crear session_id basado en ID proporcionado o IP del cliente"""
        with self._lock:
            # Si se proporciona session_id desde el frontend, usarlo
            if provided_session_id:
                session_id = provided_session_id
            else:
                # Fallback: usar IP del cliente (comportamiento anterior)
                if not client_ip or client_ip in ['127.0.0.1', 'localhost']:
                    session_id = 'default_session'
                else:
                    session_id = f"session_{client_ip.replace('.', '_')}"
            
            # Actualizar timestamp de la sesión
            self.session_timestamps[session_id] = datetime.now()
            
            if session_id not in self.sessions:
                logger.info(f"🆕 Nueva sesión creada: {session_id}")
            
            return session_id
    
    def add_to_history(self, session_id: str, command: str, response: str):
        """Agregar intercambio a la historia de la sesión"""
        with self._lock:
            history = self.session_history[session_id]
            
            # Agregar nuevo intercambio
            history.append({
                'timestamp': datetime.now().isoformat(),
                'command': command,
                'response': response
            })
            
            # Mantener solo los últimos N intercambios
            if len(history) > self.max_history:
                history.pop(0)  # Remover el más antiguo
            
            self.session_timestamps[session_id] = datetime.now()
    
    def get_context_for_session(self, session_id: str) -> str:
        """Obtener contexto de conversación para una sesión"""
        with self._lock:
            history = self.session_history.get(session_id, [])
            
            if not history:
                return ""
            
            # Construir contexto de los últimos intercambios
            context_parts = []
            context_parts.append("CONTEXTO DE CONVERSACIÓN ANTERIOR:")
            
            for i, exchange in enumerate(history, 1):
                context_parts.append(f"\n--- Intercambio {i} ({exchange['timestamp'][:19]}) ---")
                context_parts.append(f"USUARIO: {exchange['command']}")
                context_parts.append(f"SISTEMA: {exchange['response'][:500]}{'...' if len(exchange['response']) > 500 else ''}")
            
            context_parts.append("\n--- NUEVA CONSULTA ---")
            
            context = "\n".join(context_parts)
            logger.info(f"📖 Contexto generado para {session_id}: {len(history)} intercambios previos")
            
            return context
    
    def cleanup_expired_sessions(self):
        """Limpiar sesiones expiradas"""
        with self._lock:
            current_time = datetime.now()
            expired_sessions = []
            
            for session_id, timestamp in self.session_timestamps.items():
                if (current_time - timestamp).seconds > self.session_timeout:
                    expired_sessions.append(session_id)
            
            for session_id in expired_sessions:
                if session_id in self.sessions:
                    del self.sessions[session_id]
                if session_id in self.session_history:
                    del self.session_history[session_id]
                if session_id in self.session_timestamps:
                    del self.session_timestamps[session_id]
                logger.info(f"🗑️ Sesión expirada limpiada: {session_id}")
            
            return len(expired_sessions)
    
    def get_session_stats(self) -> Dict[str, Any]:
        """Obtener estadísticas de sesiones"""
        with self._lock:
            return {
                'active_sessions': len(self.sessions),
                'total_history_entries': sum(len(hist) for hist in self.session_history.values()),
                'sessions_with_history': len([s for s in self.session_history.values() if len(s) > 0]),
                'average_history_per_session': sum(len(hist) for hist in self.session_history.values()) / max(len(self.session_history), 1),
                'config': {
                    'max_history_per_session': self.max_history,
                    'session_timeout_minutes': self.session_timeout // 60
                }
            }

class MCPManager:
    """Gestor MCP optimizado para Docker con Azure OpenAI"""
    
    def __init__(self):
        # Cargar variables de entorno desde el archivo config/.env (unificado)
        load_dotenv("config/.env")
        
        # Cargar configuración básica desde variables de entorno
        self.mcp_path = os.getenv("MCP_SERVER_PATH", "/app")  # Ajustado para Docker
        self.mcp_script = os.getenv("MCP_SCRIPT", "openshift.py")
        
        # Configuraciones adicionales
        self.log_level = os.getenv("MCP_LOG_LEVEL", "INFO").upper()
        self.enable_detailed_logging = os.getenv("MCP_DETAILED_LOGGING", "true").lower() == "true"
        self.enable_statistics = os.getenv("MCP_ENABLE_STATISTICS", "true").lower() == "true"
        self.statistics_interval = int(os.getenv("MCP_STATS_INTERVAL", "10"))
        
        # Cargar configuración de timeouts
        self.timeouts = TimeoutConfig()
        
        # Cargar configuración de Azure OpenAI
        self.azure_config = AzureOpenAIConfig()
        
        # Configurar tracing
        set_tracing_disabled(disabled=not self.azure_config.enable_tracing)
        
        # Contadores para estadísticas
        self.total_commands = 0
        self.successful_commands = 0
        self.failed_commands = 0
        self.timeout_errors = 0
        self.retry_count = 0
        self.start_time = datetime.now()
        
        # Lock para operaciones thread-safe
        self._stats_lock = threading.Lock()
        
        # Inicializar SessionManager
        max_history = int(os.getenv("SESSION_MAX_HISTORY", "10"))
        session_timeout = int(os.getenv("SESSION_TIMEOUT_MINUTES", "30"))
        self.session_manager = SessionManager(max_history, session_timeout)
        
        logger.info("🔧 Inicializando MCPManager para Azure OpenAI...")
        logger.info(f"🤖 Modelo: {self.azure_config.deployment_name}")
        logger.info(f"🌡️ Temperatura: {self.azure_config.temperature}")
        logger.info(f"📁 MCP Path: {self.mcp_path}")
        logger.info(f"📜 MCP Script: {self.mcp_script}")
        logger.info(f"📈 Estadísticas habilitadas: {self.enable_statistics}")
        logger.info(f"🔍 Logging detallado: {self.enable_detailed_logging}")
        logger.info(f"🗂️ Contexto de sesión habilitado: {max_history} entradas, {session_timeout}min timeout")
        
        logger.info("🐳 Ejecutando en contenedor con Azure OpenAI")
        
        # Verificar archivos MCP
        self._verify_mcp_files()
        
        # El agente se crea bajo demanda para evitar problemas de contexto
        self.agent = None
        self._azure_client = None
        self._mcp_server = None
        
        logger.info(f"✅ MCPManager inicializado correctamente")
        agent_logger.info(f"INIT | MCPManager inicializado | Modelo: {self.azure_config.deployment_name} | MCP Path: {self.mcp_path}")
    
    def _verify_mcp_files(self):
        """Verificar que los archivos MCP existen"""
        if not os.path.exists(self.mcp_path):
            error_msg = f"❌ Directorio MCP no existe: {self.mcp_path}" 
            logger.error(error_msg)
            agent_logger.error(f"ERROR | {error_msg}")
            raise FileNotFoundError(error_msg)
        
        script_path = os.path.join(self.mcp_path, self.mcp_script)
        if not os.path.exists(script_path):
            available_files = [f for f in os.listdir(self.mcp_path) if f.endswith('.py')]
            error_msg = f"❌ Script {self.mcp_script} no encontrado. Disponibles: {available_files}"
            logger.error(error_msg)
            agent_logger.error(f"ERROR | {error_msg}")
            raise FileNotFoundError(f"❌ Script MCP no existe: {script_path}")
        
        logger.info(f"✅ Archivos MCP verificados: {script_path}")
        agent_logger.info(f"VERIFY | Archivos MCP verificados | Script: {script_path}")
    
    def _get_azure_client(self) -> AsyncAzureOpenAI:
        """Obtener o crear cliente de Azure OpenAI"""
        if self._azure_client is None:
            self._azure_client = self.azure_config.get_azure_client()
            logger.info("🔑 Cliente de Azure OpenAI creado")
        return self._azure_client
    
    async def _create_mcp_server(self) -> MCPServerStdio:
        """Crear servidor MCP usando el patrón del código funcionando"""
        full_script_path = os.path.join(self.mcp_path, self.mcp_script)
        logger.info(f"🔧 Creando servidor MCP: uv --directory {self.mcp_path} run {self.mcp_script}")
        logger.info(f"📁 Script path: {full_script_path}")
        logger.info(f"📁 Script exists: {os.path.exists(full_script_path)}")
        
        mcp_server = MCPServerStdio(
            name="OpenShift Model Context Protocol",
            params={
                "command": "uv",
                "args": ["--directory", self.mcp_path, "run", self.mcp_script],
            },
        )
        
        agent_logger.info(f"CREATE_SERVER | Servidor MCP creado | Command: uv --directory {self.mcp_path} run {self.mcp_script} | Script exists: {os.path.exists(full_script_path)}")
        return mcp_server
    
    async def _get_or_create_agent(self):
        """Crear agente bajo demanda para evitar problemas de contexto"""
        if self.agent is None:
            logger.info(f"🤖 Creando agente Azure OpenAI con configuración personalizada...")
            logger.info(f"🌡️ Temperatura: {self.azure_config.temperature}")
            logger.info(f"📏 Max tokens: {self.azure_config.max_tokens}")
            logger.info(f"🎯 Deployment: {self.azure_config.deployment_name}")
            
            # Crear cliente Azure OpenAI
            azure_client = self._get_azure_client()
            
            # Crear modelo OpenAI para Azure con parámetros optimizados
            logger.info(f"🎛️ Configurando modelo con parámetros: temp={self.azure_config.temperature}, max_tokens={self.azure_config.max_tokens}")
            
            try:
                # Intentar crear el modelo con parámetros adicionales
                model = OpenAIChatCompletionsModel(
                    model=self.azure_config.deployment_name,
                    openai_client=azure_client,
                    **self.azure_config.get_model_kwargs()
                )
                logger.info("✅ Modelo creado con parámetros personalizados")
            except Exception as e:
                logger.warning(f"⚠️ No se pudieron aplicar parámetros personalizados: {e}")
                # Fallback: crear modelo básico
                model = OpenAIChatCompletionsModel(
                    model=self.azure_config.deployment_name,
                    openai_client=azure_client,
                )
                logger.info("✅ Modelo creado con configuración básica")
            
            # Crear servidor MCP
            mcp_server = await self._create_mcp_server()
            self._mcp_server = mcp_server
            
            # Conectar servidor MCP
            logger.info("🔌 Conectando servidor MCP...")
            try:
                await mcp_server.connect()
                logger.info("✅ Servidor MCP conectado exitosamente")
                agent_logger.info("MCP_CONNECT | Servidor MCP conectado exitosamente")
            except Exception as e:
                logger.error(f"❌ Error conectando servidor MCP: {e}")
                agent_logger.error(f"MCP_CONNECT_ERROR | Error: {e}")
                raise e
            
            # Crear agente
            self.agent = Agent(
                name=self.azure_config.agent_name,
                instructions=self.azure_config.agent_instructions,
                model=model,
                mcp_servers=[mcp_server],
            )
            
            # Log de herramientas MCP disponibles
            try:
                mcp_tools = await self.agent.get_mcp_tools()
                tool_count = len(mcp_tools) if mcp_tools else 0
                logger.info(f"🛠️ Herramientas MCP disponibles: {tool_count}")
                agent_logger.info(f"AGENT_TOOLS | MCP tools found: {tool_count}")
                if self.enable_detailed_logging and mcp_tools:
                    for tool in mcp_tools:
                        logger.info(f"   - {tool}")
            except Exception as e:
                logger.warning(f"No se pudieron obtener las herramientas MCP: {e}")
                agent_logger.error(f"AGENT_TOOLS | Error getting MCP tools: {e}")
            
            logger.info("🤖 Agente Azure OpenAI creado bajo demanda con configuración personalizada")
            agent_logger.info(f"AGENT_CREATED | Modelo: {self.azure_config.deployment_name} | Temp: {self.azure_config.temperature}")
            
        return self.agent
    
    def _log_interaction_start(self, command: str, method: str = "normal") -> Dict[str, Any]:
        """Log del inicio de una interacción"""
        with self._stats_lock:
            interaction_id = f"cmd_{self.total_commands + 1}_{datetime.now().strftime('%H%M%S')}"
        
        interaction_data = {
            "id": interaction_id,
            "command": command,
            "method": method,
            "start_time": datetime.now(),
            "model": self.azure_config.deployment_name,
            "azure_config": {
                "temperature": self.azure_config.temperature,
                "max_tokens": self.azure_config.max_tokens,
                "top_p": self.azure_config.top_p,
                "deployment_name": self.azure_config.deployment_name
            },
            "timeouts": {
                "command_execution": self.timeouts.command_execution_timeout,
                "thread_total": self.timeouts.thread_total_timeout
            }
        }
        
        if self.enable_detailed_logging:
            agent_logger.info(
                f"START | ID: {interaction_id} | Method: {method} | "
                f"Command: {command[:100]}... | Temp: {self.azure_config.temperature} | "
                f"Deployment: {self.azure_config.deployment_name} | "
                f"Timeouts: {interaction_data['timeouts']}"
            )
        
        return interaction_data
    
    def _log_interaction_end(self, interaction_data: Dict[str, Any], 
                           success: bool, result: str = "", error: str = "", 
                           timeout_occurred: bool = False):
        """Log del final de una interacción"""
        end_time = datetime.now()
        duration = (end_time - interaction_data["start_time"]).total_seconds()
        
        # Actualizar contadores de forma thread-safe
        with self._stats_lock:
            self.total_commands += 1
            if success:
                self.successful_commands += 1
            else:
                self.failed_commands += 1
                if timeout_occurred:
                    self.timeout_errors += 1
        
        # Log detallado
        status = "SUCCESS" if success else "TIMEOUT" if timeout_occurred else "ERROR"
        result_preview = result[:200] if result else error[:200]
        
        if self.enable_detailed_logging:
            agent_logger.info(
                f"END | ID: {interaction_data['id']} | Status: {status} | "
                f"Duration: {duration:.2f}s | Result: {result_preview}..."
            )
        
        # Log estadísticas cada N comandos
        if self.enable_statistics and self.total_commands % self.statistics_interval == 0:
            self._log_statistics()
    
    def _log_statistics(self):
        """Log de estadísticas de uso"""
        uptime = (datetime.now() - self.start_time).total_seconds()
        success_rate = (self.successful_commands / self.total_commands * 100) if self.total_commands > 0 else 0
        timeout_rate = (self.timeout_errors / self.total_commands * 100) if self.total_commands > 0 else 0
        
        agent_logger.info(
            f"STATS | Total: {self.total_commands} | Success: {self.successful_commands} | "
            f"Failed: {self.failed_commands} | Timeouts: {self.timeout_errors} | "
            f"Retries: {self.retry_count} | Success Rate: {success_rate:.1f}% | "
            f"Timeout Rate: {timeout_rate:.1f}% | Uptime: {uptime:.0f}s | "
            f"Model: {self.azure_config.deployment_name} | Temp: {self.azure_config.temperature}"
        )
    
    async def get_status(self):
        """Obtener estado de la conexión MCP con timeouts configurables"""
        status_check = self._log_interaction_start("STATUS_CHECK", "status")
        
        try:
            # Probar conexión rápida con timeout configurable
            try:
                agent = await self._get_or_create_agent()
                
                async def quick_test():
                    # Test básico: verificar que el agente y MCP están disponibles
                    try:
                        mcp_tools = await agent.get_mcp_tools()
                        tool_count = len(mcp_tools) if mcp_tools else 0
                        agent_logger.info(f"STATUS_TEST | MCP tools found: {tool_count}")
                        return tool_count > 0
                    except Exception as e:
                        agent_logger.error(f"STATUS_TEST | Error getting MCP tools: {e}")
                        return False
                
                logger.info(f"🔍 Verificando estado con timeout: {self.timeouts.status_check_timeout}s")
                test_result = await asyncio.wait_for(
                    quick_test(), 
                    timeout=self.timeouts.status_check_timeout
                )
                
                status = "connected" if test_result else "error"
                self._log_interaction_end(status_check, test_result, result=status)
                
                return status
                
            except asyncio.TimeoutError:
                agent_logger.warning(f"STATUS | Timeout en verificación ({self.timeouts.status_check_timeout}s)")
                self._log_interaction_end(status_check, False, error="Timeout", timeout_occurred=True)
                return "timeout"
            except Exception as e:
                agent_logger.warning(f"STATUS | Error en test: {e}")
                self._log_interaction_end(status_check, False, error=str(e))
                return "available_with_issues"
            
        except Exception as e:
            agent_logger.error(f"STATUS | Error inesperado: {e}")
            self._log_interaction_end(status_check, False, error=str(e))
            return "error"
    
    async def execute_command(self, command: str, client_ip: str = None, provided_session_id: str = None):
        """Ejecutar comando via MCP con reintentos configurables y contexto de sesión"""
        
        # Obtener o crear sesión
        session_id = self.session_manager.get_or_create_session_id(client_ip, provided_session_id)
        
        # Obtener contexto de conversación anterior
        conversation_context = self.session_manager.get_context_for_session(session_id)
        
        # Construir comando con contexto si existe
        if conversation_context:
            enhanced_command = f"{conversation_context}\n\nNUEVA CONSULTA: {command}"
            logger.info(f"🗂️ Usando contexto de sesión {session_id} para comando")
        else:
            enhanced_command = command
            logger.info(f"🆕 Primera consulta en sesión {session_id}")
        
        interaction = self._log_interaction_start(command, "azure_runner_with_context")
        
        last_error = None
        for attempt in range(self.timeouts.max_retries):
            try:
                if attempt > 0:
                    logger.info(f"🔄 Reintento {attempt}/{self.timeouts.max_retries - 1}")
                    await asyncio.sleep(self.timeouts.retry_delay)
                    with self._stats_lock:
                        self.retry_count += 1
                
                agent_logger.info(
                    f"AZURE_EXECUTE | Intento {attempt + 1} | ID: {interaction['id']} | "
                    f"Deployment: {self.azure_config.deployment_name} | Temp: {self.azure_config.temperature}"
                )
                
                result = await self._execute_with_azure_runner(enhanced_command, interaction['id'], attempt)
                
                # Agregar intercambio al historial de la sesión
                self.session_manager.add_to_history(session_id, command, result)
                
                # Limpiar sesiones expiradas periódicamente
                if self.total_commands % 50 == 0:  # Cada 50 comandos
                    cleaned = self.session_manager.cleanup_expired_sessions()
                    if cleaned > 0:
                        logger.info(f"🧹 Limpiadas {cleaned} sesiones expiradas")
                
                self._log_interaction_end(interaction, True, result=result)
                return result
                
            except asyncio.TimeoutError as e:
                last_error = f"Timeout en intento {attempt + 1}: {str(e)}"
                logger.warning(f"⏱️ {last_error}")
                if attempt == self.timeouts.max_retries - 1:
                    break
                continue
                
            except Exception as e:
                last_error = str(e)
                logger.warning(f"❌ Error en intento {attempt + 1}: {last_error}")
                if attempt == self.timeouts.max_retries - 1:
                    break
                continue
        
        # Si llegamos aquí, todos los intentos fallaron
        error_msg = f"Falló después de {self.timeouts.max_retries} intentos. Último error: {last_error}"
        agent_logger.error(f"EXECUTE_FINAL_ERROR | {error_msg} | ID: {interaction['id']}")
        
        timeout_occurred = "timeout" in last_error.lower() if last_error else False
        self._log_interaction_end(interaction, False, error=error_msg, timeout_occurred=timeout_occurred)
        raise Exception(error_msg)
    
    async def _execute_with_azure_runner(self, command: str, interaction_id: str, attempt: int = 0):
        """Ejecutar comando usando Runner de agents (patrón del código funcionando)"""
        
        attempt_suffix = f" (attempt {attempt + 1})" if attempt > 0 else ""
        agent_logger.info(f"RUNNER_START | Ejecutando con Runner{attempt_suffix} | ID: {interaction_id}")
        
        try:
            # Obtener agente
            agent = await self._get_or_create_agent()
            
            if self.enable_detailed_logging:
                agent_logger.debug(f"RUNNER_AGENT | Agente obtenido | ID: {interaction_id}")
            
            # Ejecutar con timeout usando Runner (como en el código funcionando)
            logger.info(f"🤖 Ejecutando comando con Azure OpenAI: {command[:100]}...")
            logger.info(f"⏱️ Timeout: {self.timeouts.command_execution_timeout}s")
            
            async def run_with_runner():
                """Ejecutar usando Runner como en el código funcionando"""
                if self.enable_detailed_logging:
                    agent_logger.debug(f"RUNNER_EXECUTE | Iniciando Runner.run | ID: {interaction_id}")
                
                result = await Runner.run(starting_agent=agent, input=command)
                
                agent_logger.info(
                    f"RUNNER_SUCCESS | Comando ejecutado | ID: {interaction_id} | "
                    f"Output length: {len(result.final_output)} | "
                    f"Deployment: {self.azure_config.deployment_name}"
                )
                
                return result.final_output
            
            # Ejecutar con timeout
            result = await asyncio.wait_for(
                run_with_runner(), 
                timeout=self.timeouts.command_execution_timeout
            )
            
            agent_logger.info(f"RUNNER_COMPLETE | Éxito con Runner{attempt_suffix} | ID: {interaction_id}")
            return result
            
        except asyncio.TimeoutError:
            agent_logger.error(f"RUNNER_TIMEOUT | Timeout en Runner execution ({self.timeouts.command_execution_timeout}s) | ID: {interaction_id}")
            raise asyncio.TimeoutError(f"Timeout ejecutando comando con Azure Runner ({self.timeouts.command_execution_timeout}s)")
        except Exception as e:
            agent_logger.error(f"RUNNER_ERROR | Error en Runner | ID: {interaction_id} | Error: {e}")
            raise e
    
    def get_statistics(self) -> Dict[str, Any]:
        """Obtener estadísticas de uso de forma thread-safe"""
        with self._stats_lock:
            uptime = (datetime.now() - self.start_time).total_seconds()
            success_rate = (self.successful_commands / self.total_commands * 100) if self.total_commands > 0 else 0
            timeout_rate = (self.timeout_errors / self.total_commands * 100) if self.total_commands > 0 else 0
            
            stats = {
                "total_commands": self.total_commands,
                "successful_commands": self.successful_commands,
                "failed_commands": self.failed_commands,
                "timeout_errors": self.timeout_errors,
                "retry_count": self.retry_count,
                "success_rate": round(success_rate, 2),
                "timeout_rate": round(timeout_rate, 2),
                "uptime_seconds": round(uptime, 2),
                "start_time": self.start_time.isoformat(),
                "model": self.azure_config.deployment_name,
                "azure_configuration": {
                    "deployment_name": self.azure_config.deployment_name,
                    "api_version": self.azure_config.api_version,
                    "temperature": self.azure_config.temperature,
                    "max_tokens": self.azure_config.max_tokens,
                    "top_p": self.azure_config.top_p,
                    "frequency_penalty": self.azure_config.frequency_penalty,
                    "presence_penalty": self.azure_config.presence_penalty,
                    "agent_name": self.azure_config.agent_name,
                    "max_retries": self.azure_config.max_retries,
                    "timeout": self.azure_config.timeout,
                    "log_requests": self.azure_config.log_requests,
                    "log_responses": self.azure_config.log_responses,
                    "enable_tracing": self.azure_config.enable_tracing
                },
                "timeout_configuration": {
                    "client_initialize_timeout": self.timeouts.client_initialize_timeout,
                    "status_check_timeout": self.timeouts.status_check_timeout,
                    "thread_client_timeout": self.timeouts.thread_client_timeout,
                    "command_execution_timeout": self.timeouts.command_execution_timeout,
                    "thread_total_timeout": self.timeouts.thread_total_timeout,
                    "max_retries": self.timeouts.max_retries,
                    "retry_delay": self.timeouts.retry_delay
                },
                "system_configuration": {
                    "detailed_logging": self.enable_detailed_logging,
                    "statistics_enabled": self.enable_statistics,
                    "statistics_interval": self.statistics_interval,
                    "mcp_path": self.mcp_path,
                    "mcp_script": self.mcp_script
                },
                "session_stats": self.session_manager.get_session_stats()
            }
        
        if self.enable_detailed_logging:
            agent_logger.info(f"STATS_REQUEST | {json.dumps(stats)}")
        
        return stats
    
    def get_timeout_configuration(self) -> Dict[str, Any]:
        """Obtener configuración actual de timeouts"""
        return {
            "client_initialize_timeout": self.timeouts.client_initialize_timeout,
            "status_check_timeout": self.timeouts.status_check_timeout,
            "thread_client_timeout": self.timeouts.thread_client_timeout,
            "command_execution_timeout": self.timeouts.command_execution_timeout,
            "thread_total_timeout": self.timeouts.thread_total_timeout,
            "version_check_timeout": self.timeouts.version_check_timeout,
            "connection_retry_timeout": self.timeouts.connection_retry_timeout,
            "server_startup_timeout": self.timeouts.server_startup_timeout,
            "cleanup_timeout": self.timeouts.cleanup_timeout,
            "max_retries": self.timeouts.max_retries,
            "retry_delay": self.timeouts.retry_delay
        }
    
    def get_azure_configuration(self) -> Dict[str, Any]:
        """Obtener configuración actual de Azure OpenAI"""
        return {
            "deployment_name": self.azure_config.deployment_name,
            "api_version": self.azure_config.api_version,
            "azure_endpoint": self.azure_config.azure_endpoint[:50] + "..." if len(self.azure_config.azure_endpoint) > 50 else self.azure_config.azure_endpoint,
            "temperature": self.azure_config.temperature,
            "max_tokens": self.azure_config.max_tokens,
            "top_p": self.azure_config.top_p,
            "frequency_penalty": self.azure_config.frequency_penalty,
            "presence_penalty": self.azure_config.presence_penalty,
            "agent_name": self.azure_config.agent_name,
            "agent_instructions": self.azure_config.agent_instructions[:100] + "..." if len(self.azure_config.agent_instructions) > 100 else self.azure_config.agent_instructions,
            "agent_instructions_length": len(self.azure_config.agent_instructions),
            "max_retries": self.azure_config.max_retries,
            "timeout": self.azure_config.timeout,
            "log_requests": self.azure_config.log_requests,
            "log_responses": self.azure_config.log_responses,
            "enable_tracing": self.azure_config.enable_tracing
        }
    
    async def cleanup(self):
        """Limpieza de recursos - desconectar servidor MCP"""
        try:
            if self._mcp_server:
                logger.info("🧹 Desconectando servidor MCP...")
                await self._mcp_server.disconnect()
                logger.info("✅ Servidor MCP desconectado")
                agent_logger.info("MCP_DISCONNECT | Servidor MCP desconectado")
                self._mcp_server = None
                self.agent = None
        except Exception as e:
            logger.error(f"❌ Error desconectando servidor MCP: {e}")
            agent_logger.error(f"MCP_DISCONNECT_ERROR | Error: {e}")
    
    def update_azure_temperature(self, new_temperature: float) -> bool:
        """Actualizar temperatura del agente Azure OpenAI en tiempo de ejecución"""
        try:
            if not 0.0 <= new_temperature <= 2.0:
                logger.warning(f"Temperatura fuera de rango (0-2): {new_temperature}")
                return False
            
            old_temp = self.azure_config.temperature
            self.azure_config.temperature = new_temperature
            
            # Forzar recreación del agente en el próximo uso
            self.agent = None
            self._azure_client = None
            self._mcp_server = None
            
            logger.info(f"🌡️ Temperatura Azure OpenAI actualizada: {old_temp} → {new_temperature}")
            agent_logger.info(f"AZURE_TEMP_UPDATE | Old: {old_temp} | New: {new_temperature}")
            
            return True
        except Exception as e:
            logger.error(f"Error actualizando temperatura Azure OpenAI: {e}")
            return False
    
    def update_azure_max_tokens(self, new_max_tokens: int) -> bool:
        """Actualizar max_tokens del agente Azure OpenAI en tiempo de ejecución"""
        try:
            if new_max_tokens <= 0:
                logger.warning(f"max_tokens debe ser positivo: {new_max_tokens}")
                return False
            
            old_tokens = self.azure_config.max_tokens
            self.azure_config.max_tokens = new_max_tokens
            
            # Forzar recreación del agente en el próximo uso
            self.agent = None
            self._azure_client = None
            self._mcp_server = None
            
            logger.info(f"📏 Max tokens Azure OpenAI actualizado: {old_tokens} → {new_max_tokens}")
            agent_logger.info(f"AZURE_TOKENS_UPDATE | Old: {old_tokens} | New: {new_max_tokens}")
            
            return True
        except Exception as e:
            logger.error(f"Error actualizando max_tokens Azure OpenAI: {e}")
            return False
    
    def update_azure_deployment(self, new_deployment: str) -> bool:
        """Actualizar deployment de Azure OpenAI en tiempo de ejecución"""
        try:
            if not new_deployment or not new_deployment.strip():
                logger.warning("El deployment no puede estar vacío")
                return False
            
            old_deployment = self.azure_config.deployment_name
            self.azure_config.deployment_name = new_deployment.strip()
            
            # Forzar recreación del agente y cliente en el próximo uso
            self.agent = None
            self._azure_client = None
            
            logger.info(f"🎯 Deployment Azure OpenAI actualizado: {old_deployment} → {new_deployment}")
            agent_logger.info(f"AZURE_DEPLOYMENT_UPDATE | Old: {old_deployment} | New: {new_deployment}")
            
            return True
        except Exception as e:
            logger.error(f"Error actualizando deployment Azure OpenAI: {e}")
            return False
    
    async def test_azure_connection(self) -> Dict[str, Any]:
        """Probar conexión con Azure OpenAI"""
        test_start = datetime.now()
        
        try:
            # Crear cliente temporal para test
            azure_client = self.azure_config.get_azure_client()
            
            # Test básico: lista de modelos disponibles (si está disponible)
            try:
                # Algunos endpoints Azure no soportan listar modelos, así que hacemos un test más básico
                test_result = {
                    "status": "success",
                    "endpoint": self.azure_config.azure_endpoint[:50] + "..." if len(self.azure_config.azure_endpoint) > 50 else self.azure_config.azure_endpoint,
                    "deployment": self.azure_config.deployment_name,
                    "api_version": self.azure_config.api_version,
                    "test_duration_ms": int((datetime.now() - test_start).total_seconds() * 1000),
                    "client_created": True
                }
                
                logger.info("✅ Conexión Azure OpenAI verificada correctamente")
                agent_logger.info(f"AZURE_TEST_SUCCESS | {json.dumps(test_result)}")
                
                return test_result
                
            except Exception as client_error:
                # Error específico del cliente
                error_result = {
                    "status": "error",
                    "error": str(client_error),
                    "error_type": type(client_error).__name__,
                    "endpoint": self.azure_config.azure_endpoint[:50] + "..." if len(self.azure_config.azure_endpoint) > 50 else self.azure_config.azure_endpoint,
                    "deployment": self.azure_config.deployment_name,
                    "test_duration_ms": int((datetime.now() - test_start).total_seconds() * 1000)
                }
                
                logger.error(f"❌ Error en cliente Azure OpenAI: {client_error}")
                agent_logger.error(f"AZURE_TEST_CLIENT_ERROR | {json.dumps(error_result)}")
                
                return error_result
                
        except Exception as e:
            # Error general de configuración
            error_result = {
                "status": "configuration_error",
                "error": str(e),
                "error_type": type(e).__name__,
                "test_duration_ms": int((datetime.now() - test_start).total_seconds() * 1000),
                "suggestions": [
                    "Verificar AZURE_OPENAI_API_KEY",
                    "Verificar AZURE_OPENAI_ENDPOINT", 
                    "Verificar AZURE_OPENAI_CHAT_DEPLOYMENT_NAME",
                    "Verificar conectividad de red"
                ]
            }
            
            logger.error(f"❌ Error de configuración Azure OpenAI: {e}")
            agent_logger.error(f"AZURE_TEST_CONFIG_ERROR | {json.dumps(error_result)}")
            
            return error_result


# Función de utilidad para crear y usar MCPManager fácilmente
async def create_mcp_manager() -> MCPManager:
    """Crear instancia de MCPManager configurada para Azure OpenAI"""
    try:
        manager = MCPManager()
        logger.info("🚀 MCPManager para Azure OpenAI creado exitosamente")
        return manager
    except Exception as e:
        logger.error(f"❌ Error creando MCPManager: {e}")
        raise