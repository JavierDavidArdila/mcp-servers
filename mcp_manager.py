# mcp_manager.py - Versión optimizada para Docker con timeouts y configuración de agente
import asyncio
import sys
import logging
import os
import json
from datetime import datetime
from pydantic_ai import Agent
from pydantic_ai.mcp import MCPServerStdio
from typing import Optional, Dict, Any, List
import threading
import concurrent.futures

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

class AgentConfig:
    """Configuración parametrizada del agente desde variables de entorno"""
    
    def __init__(self):
        # Modelo y configuración básica
        self.model = os.getenv("AGENT_MODEL", "claude-3-5-haiku-20241022")
        
        # Parámetros de generación
        self.temperature = self._parse_float("AGENT_TEMPERATURE", 0.7)
        self.max_tokens = self._parse_int("AGENT_MAX_TOKENS", 4096)
        self.top_p = self._parse_float("AGENT_TOP_P", 0.9)
        self.top_k = self._parse_int("AGENT_TOP_K", None)  # None = sin límite
        
        # Configuración de comportamiento
        self.system_prompt = os.getenv("AGENT_SYSTEM_PROMPT", "")
        self.retry_attempts = self._parse_int("AGENT_RETRY_ATTEMPTS", 3)
        self.retry_delay = self._parse_float("AGENT_RETRY_DELAY", 1.0)
        
        # Configuración de streaming
        self.enable_streaming = self._parse_bool("AGENT_ENABLE_STREAMING", False)
        
        # Configuración de seguridad y filtros
        self.max_prompt_length = self._parse_int("AGENT_MAX_PROMPT_LENGTH", 32000)
        self.enable_content_filter = self._parse_bool("AGENT_ENABLE_CONTENT_FILTER", True)
        
        # Configuración de contexto
        self.context_window_size = self._parse_int("AGENT_CONTEXT_WINDOW", 8192)
        self.preserve_conversation = self._parse_bool("AGENT_PRESERVE_CONVERSATION", True)
        
        # Configuración específica de OpenAI (si aplica)
        self.frequency_penalty = self._parse_float("AGENT_FREQUENCY_PENALTY", 0.0)
        self.presence_penalty = self._parse_float("AGENT_PRESENCE_PENALTY", 0.0)
        self.stop_sequences = self._parse_list("AGENT_STOP_SEQUENCES", [])
        
        # Configuración específica de Anthropic Claude
        self.claude_version = os.getenv("AGENT_CLAUDE_VERSION", "3.5")
        self.claude_safety_level = os.getenv("AGENT_CLAUDE_SAFETY_LEVEL", "standard")
        
        # Configuración de logging del agente
        self.log_requests = self._parse_bool("AGENT_LOG_REQUESTS", True)
        self.log_responses = self._parse_bool("AGENT_LOG_RESPONSES", True)
        self.log_token_usage = self._parse_bool("AGENT_LOG_TOKEN_USAGE", True)
        
        # Configuración de cache
        self.enable_response_cache = self._parse_bool("AGENT_ENABLE_CACHE", False)
        self.cache_ttl_seconds = self._parse_int("AGENT_CACHE_TTL", 3600)
        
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
    
    def _parse_list(self, env_var: str, default: List[str]) -> List[str]:
        """Parse lista separada por comas"""
        value = os.getenv(env_var, "")
        if not value.strip():
            return default
        return [item.strip() for item in value.split(",") if item.strip()]
    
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
            # Configuración básica
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "top_k": self.top_k,
            
            # Configuración de comportamiento
            "system_prompt_length": len(self.system_prompt),
            "retry_attempts": self.retry_attempts,
            "retry_delay": self.retry_delay,
            "enable_streaming": self.enable_streaming,
            
            # Configuración de seguridad
            "max_prompt_length": self.max_prompt_length,
            "enable_content_filter": self.enable_content_filter,
            "context_window_size": self.context_window_size,
            
            # Configuración específica
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "stop_sequences": len(self.stop_sequences),
            "claude_version": self.claude_version,
            "claude_safety_level": self.claude_safety_level,
            
            # Configuración de logging
            "log_requests": self.log_requests,
            "log_responses": self.log_responses,
            "log_token_usage": self.log_token_usage,
            
            # Cache
            "enable_response_cache": self.enable_response_cache,
            "cache_ttl_seconds": self.cache_ttl_seconds
        }
        
        logger.info("🤖 Configuración del agente cargada:")
        for key, value in config_info.items():
            logger.info(f"   {key}: {value}")
        
        agent_logger.info(f"AGENT_CONFIG | {json.dumps(config_info)}")
    
    def get_agent_kwargs(self) -> Dict[str, Any]:
        """Obtener argumentos para crear el agente"""
        from pydantic_ai.settings import ModelSettings
        
        kwargs = {}
        
        # Agregar system prompt si está configurado
        if self.system_prompt:
            kwargs['system_prompt'] = self.system_prompt
        
        # Los parámetros del modelo van en model_settings
        model_settings_dict = {}
        
        # Solo agregar parámetros que sean diferentes de los defaults
        if self.temperature != 0.7:
            model_settings_dict['temperature'] = self.temperature
        if self.max_tokens != 4096:
            model_settings_dict['max_tokens'] = self.max_tokens
        if self.top_p != 0.9:
            model_settings_dict['top_p'] = self.top_p
        
        # Parámetros específicos por modelo
        if "gpt" in self.model.lower() or "openai" in self.model.lower():
            if self.frequency_penalty != 0.0:
                model_settings_dict['frequency_penalty'] = self.frequency_penalty
            if self.presence_penalty != 0.0:
                model_settings_dict['presence_penalty'] = self.presence_penalty
            if self.stop_sequences:
                model_settings_dict['stop'] = self.stop_sequences
        
        elif "claude" in self.model.lower():
            if self.top_k is not None:
                model_settings_dict['top_k'] = self.top_k
            if self.stop_sequences:
                model_settings_dict['stop_sequences'] = self.stop_sequences
        
        # Crear ModelSettings si hay configuraciones
        if model_settings_dict:
            kwargs['model_settings'] = ModelSettings(**model_settings_dict)
        
        # Otros parámetros del agente
        if self.retry_attempts != 3:
            kwargs['retries'] = self.retry_attempts
        
        return kwargs

class TimeoutConfig:
    """Configuración centralizada de timeouts desde variables de entorno"""
    
    def __init__(self):
        # Cargar timeouts desde variables de entorno con valores por defecto
        self.client_initialize_timeout = int(os.getenv("MCP_CLIENT_INIT_TIMEOUT", "30"))
        self.status_check_timeout = int(os.getenv("MCP_STATUS_CHECK_TIMEOUT", "5"))
        self.thread_client_timeout = int(os.getenv("MCP_THREAD_CLIENT_TIMEOUT", "20"))
        self.command_execution_timeout = int(os.getenv("MCP_COMMAND_EXEC_TIMEOUT", "30"))
        self.thread_total_timeout = int(os.getenv("MCP_THREAD_TOTAL_TIMEOUT", "45"))
        self.version_check_timeout = int(os.getenv("MCP_VERSION_CHECK_TIMEOUT", "10"))
        
        # Timeouts adicionales configurables
        self.connection_retry_timeout = int(os.getenv("MCP_CONNECTION_RETRY_TIMEOUT", "60"))
        self.server_startup_timeout = int(os.getenv("MCP_SERVER_STARTUP_TIMEOUT", "15"))
        self.cleanup_timeout = int(os.getenv("MCP_CLEANUP_TIMEOUT", "5"))
        
        # Configuraciones de reintento
        self.max_retries = int(os.getenv("MCP_MAX_RETRIES", "3"))
        self.retry_delay = float(os.getenv("MCP_RETRY_DELAY", "1.0"))
        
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

class MCPManager:
    """Gestor MCP optimizado para Docker con timeouts y configuración de agente parametrizada"""
    
    def __init__(self):
        # Cargar configuración básica desde variables de entorno
        self.mcp_path = os.getenv("MCP_SERVER_PATH", ".")
        self.mcp_script = os.getenv("MCP_SCRIPT", "openshift.py")
        
        # Configuraciones adicionales
        self.log_level = os.getenv("MCP_LOG_LEVEL", "INFO").upper()
        self.enable_detailed_logging = os.getenv("MCP_DETAILED_LOGGING", "true").lower() == "true"
        self.enable_statistics = os.getenv("MCP_ENABLE_STATISTICS", "true").lower() == "true"
        self.statistics_interval = int(os.getenv("MCP_STATS_INTERVAL", "10"))
        
        # Cargar configuración de timeouts
        self.timeouts = TimeoutConfig()
        
        # Cargar configuración del agente
        self.agent_config = AgentConfig()
        
        # Contadores para estadísticas
        self.total_commands = 0
        self.successful_commands = 0
        self.failed_commands = 0
        self.timeout_errors = 0
        self.retry_count = 0
        self.start_time = datetime.now()
        
        # Lock para operaciones thread-safe
        self._stats_lock = threading.Lock()
        
        logger.info("🔧 Inicializando MCPManager...")
        logger.info(f"📊 Modelo: {self.agent_config.model}")
        logger.info(f"🌡️ Temperatura: {self.agent_config.temperature}")
        logger.info(f"📁 MCP Path: {self.mcp_path}")
        logger.info(f"📜 MCP Script: {self.mcp_script}")
        logger.info(f"📈 Estadísticas habilitadas: {self.enable_statistics}")
        logger.info(f"🔍 Logging detallado: {self.enable_detailed_logging}")
        
        # NO configurar políticas de event loop en Docker - causan problemas
        logger.info("🐳 Ejecutando en contenedor - usando configuración por defecto")
        
        # Verificar archivos MCP
        self._verify_mcp_files()
        
        # Crear servidor MCP
        self.mcp_server = self._create_mcp_server()
        
        # NO crear agente aquí - se crea bajo demanda para evitar problemas de contexto
        self.agent = None
        
        logger.info(f"✅ MCPManager inicializado correctamente")
        agent_logger.info(f"INIT | MCPManager inicializado | Modelo: {self.agent_config.model} | MCP Path: {self.mcp_path}")
    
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
    
    def _create_mcp_server(self):
        """Crear servidor MCP"""
        script_path = os.path.join(self.mcp_path, self.mcp_script)
        
        logger.info(f"🔧 Creando servidor MCP: python {script_path}")
        logger.info(f"⏱️ Timeout de inicialización: {self.timeouts.client_initialize_timeout}s")
        agent_logger.info(f"CREATE_SERVER | Servidor MCP creado | Command: python {script_path}")
        
        return MCPServerStdio("python", args=[script_path])
    
    def _get_or_create_agent(self):
        """Crear agente bajo demanda para evitar problemas de contexto"""
        if self.agent is None:
            logger.info(f"🤖 Creando agente con configuración personalizada...")
            logger.info(f"🌡️ Temperatura: {self.agent_config.temperature}")
            logger.info(f"📏 Max tokens: {self.agent_config.max_tokens}")
            
            # Obtener argumentos de configuración del agente
            agent_kwargs = self.agent_config.get_agent_kwargs()
            
            # Agregar configuración base (sin client_initialize_timeout que no es válido)
            agent_kwargs.update({
                'model': self.agent_config.model,
                'mcp_servers': [self.mcp_server],
            })
            
            # Log de argumentos que se van a usar
            logger.info(f"🔧 Argumentos del agente: {list(agent_kwargs.keys())}")
            
            self.agent = Agent(**agent_kwargs)
            
            logger.info("🤖 Agente MCP creado bajo demanda con configuración personalizada")
            agent_logger.info(f"AGENT_CREATED | Modelo: {self.agent_config.model} | Temp: {self.agent_config.temperature}")
            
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
            "model": self.agent_config.model,
            "agent_config": {
                "temperature": self.agent_config.temperature,
                "max_tokens": self.agent_config.max_tokens,
                "top_p": self.agent_config.top_p
            },
            "timeouts": {
                "command_execution": self.timeouts.command_execution_timeout,
                "thread_total": self.timeouts.thread_total_timeout
            }
        }
        
        if self.enable_detailed_logging:
            agent_logger.info(
                f"START | ID: {interaction_id} | Method: {method} | "
                f"Command: {command[:100]}... | Temp: {self.agent_config.temperature} | "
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
            f"Model: {self.agent_config.model} | Temp: {self.agent_config.temperature}"
        )
    
    async def get_status(self):
        """Obtener estado de la conexión MCP con timeouts configurables"""
        status_check = self._log_interaction_start("STATUS_CHECK", "status")
        
        try:
            # Verificar si podemos detectar Python de Microsoft Store (no aplica en Docker)
            python_path = sys.executable
            
            if "WindowsApps" in python_path:
                agent_logger.warning("STATUS | Python de Microsoft Store detectado")
                self._log_interaction_end(status_check, False, error="Windows Store Python")
                return "windows_store_python_error"
            
            # Probar conexión rápida con timeout configurable
            try:
                agent = self._get_or_create_agent()
                
                async def quick_test():
                    async with agent.run_mcp_servers():
                        return True
                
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
    
    async def execute_command(self, command: str):
        """Ejecutar comando via MCP con reintentos configurables"""
        
        interaction = self._log_interaction_start(command, "thread_with_retry")
        
        last_error = None
        for attempt in range(self.timeouts.max_retries):
            try:
                if attempt > 0:
                    logger.info(f"🔄 Reintento {attempt}/{self.timeouts.max_retries - 1}")
                    await asyncio.sleep(self.timeouts.retry_delay)
                    with self._stats_lock:
                        self.retry_count += 1
                
                agent_logger.info(
                    f"DOCKER_EXECUTE | Intento {attempt + 1} | ID: {interaction['id']} | "
                    f"Temp: {self.agent_config.temperature}"
                )
                
                result = await self._execute_in_thread_optimized(command, interaction['id'], attempt)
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
                
                if "WindowsApps" in str(e) or isinstance(e, NotImplementedError):
                    error_msg = f"{last_error}\n\n🪟 Problema de Python de Microsoft Store detectado."
                    error_msg += "\n✅ Solución: Instala Python desde python.org y reinicia el servidor"
                    self._log_interaction_end(interaction, False, error=error_msg)
                    raise Exception(error_msg)
                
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
    
    async def _execute_in_thread_optimized(self, command: str, interaction_id: str, attempt: int = 0):
        """Ejecutar en thread separado optimizado con timeouts configurables"""
        
        attempt_suffix = f" (attempt {attempt + 1})" if attempt > 0 else ""
        agent_logger.info(f"THREAD_START | Ejecutando en thread{attempt_suffix} | ID: {interaction_id}")
        
        def run_in_isolated_thread():
            """Ejecutar en thread completamente aislado"""
            thread_id = threading.get_ident()
            
            if self.enable_detailed_logging:
                agent_logger.debug(f"THREAD_INIT | Thread ID: {thread_id} | Interaction: {interaction_id}")
            
            try:
                # Crear event loop completamente nuevo y aislado
                new_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(new_loop)
                
                if self.enable_detailed_logging:
                    agent_logger.debug(f"THREAD_LOOP | Nuevo event loop | Thread: {thread_id}")
                
                # Crear agente completamente nuevo para este thread con configuración personalizada
                thread_mcp_server = MCPServerStdio("python", args=[os.path.join(self.mcp_path, self.mcp_script)])
                
                # Obtener argumentos de configuración del agente
                agent_kwargs = self.agent_config.get_agent_kwargs()
                agent_kwargs.update({
                    'model': self.agent_config.model,
                    'mcp_servers': [thread_mcp_server],
                })
                
                thread_agent = Agent(**agent_kwargs)
                
                if self.enable_detailed_logging:
                    agent_logger.debug(
                        f"THREAD_AGENT | Agente creado | Thread: {thread_id} | "
                        f"Temp: {self.agent_config.temperature}"
                    )
                
                async def execute_in_new_context():
                    """Ejecutar en contexto completamente nuevo"""
                    if self.enable_detailed_logging:
                        agent_logger.debug(f"THREAD_CONTEXT | Estableciendo contexto MCP | Thread: {thread_id}")
                    
                    try:
                        async with thread_agent.run_mcp_servers():
                            if self.enable_detailed_logging:
                                agent_logger.debug(f"THREAD_EXECUTE | Ejecutando comando | Thread: {thread_id}")
                            
                            result = await thread_agent.run(command)
                            
                            agent_logger.info(
                                f"THREAD_SUCCESS | Comando ejecutado | Thread: {thread_id} | "
                                f"Result length: {len(result.output)} | Temp: {self.agent_config.temperature}"
                            )
                            
                            return result.output
                    except Exception as inner_error:
                        agent_logger.error(f"THREAD_INNER_ERROR | Error en contexto MCP | Thread: {thread_id} | Error: {inner_error}")
                        raise inner_error
                
                # Ejecutar con timeout configurable
                logger.info(f"⏱️ Ejecutando comando con timeout: {self.timeouts.command_execution_timeout}s")
                return new_loop.run_until_complete(
                    asyncio.wait_for(execute_in_new_context(), timeout=self.timeouts.command_execution_timeout)
                )
                
            except Exception as thread_error:
                agent_logger.error(
                    f"THREAD_ERROR | Error en thread | Thread: {thread_id} | "
                    f"Error: {str(thread_error)} | Type: {type(thread_error).__name__}"
                )
                raise thread_error
            finally:
                try:
                    if 'new_loop' in locals():
                        new_loop.close()
                        if self.enable_detailed_logging:
                            agent_logger.debug(f"THREAD_CLEANUP | Event loop cerrado | Thread: {thread_id}")
                except Exception as cleanup_error:
                    agent_logger.warning(f"THREAD_CLEANUP_ERROR | {cleanup_error}")
        
        # Ejecutar en thread con timeout configurable
        try:
            logger.info(f"🧵 Ejecutando en thread con timeout total: {self.timeouts.thread_total_timeout}s")
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(run_in_isolated_thread)
                result = future.result(timeout=self.timeouts.thread_total_timeout)
        except concurrent.futures.TimeoutError:
            agent_logger.error(f"THREAD_TIMEOUT | Timeout en thread execution ({self.timeouts.thread_total_timeout}s) | ID: {interaction_id}")
            raise asyncio.TimeoutError(f"Timeout ejecutando comando en thread separado ({self.timeouts.thread_total_timeout}s)")
        except Exception as executor_error:
            agent_logger.error(f"THREAD_EXECUTOR_ERROR | Error en executor | ID: {interaction_id} | Error: {executor_error}")
            raise executor_error
        
        agent_logger.info(f"THREAD_COMPLETE | Éxito en thread{attempt_suffix} | ID: {interaction_id}")
        return result
    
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
                "model": self.agent_config.model,
                "agent_configuration": {
                    "model": self.agent_config.model,
                    "temperature": self.agent_config.temperature,
                    "max_tokens": self.agent_config.max_tokens,
                    "top_p": self.agent_config.top_p,
                    "top_k": self.agent_config.top_k,
                    "frequency_penalty": self.agent_config.frequency_penalty,
                    "presence_penalty": self.agent_config.presence_penalty,
                    "stop_sequences_count": len(self.agent_config.stop_sequences),
                    "claude_version": self.agent_config.claude_version,
                    "claude_safety_level": self.agent_config.claude_safety_level,
                    "enable_streaming": self.agent_config.enable_streaming,
                    "system_prompt_length": len(self.agent_config.system_prompt),
                    "context_window_size": self.agent_config.context_window_size,
                    "enable_content_filter": self.agent_config.enable_content_filter,
                    "enable_response_cache": self.agent_config.enable_response_cache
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
                }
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
    
    def get_agent_configuration(self) -> Dict[str, Any]:
        """Obtener configuración actual del agente"""
        return {
            "model": self.agent_config.model,
            "temperature": self.agent_config.temperature,
            "max_tokens": self.agent_config.max_tokens,
            "top_p": self.agent_config.top_p,
            "top_k": self.agent_config.top_k,
            "frequency_penalty": self.agent_config.frequency_penalty,
            "presence_penalty": self.agent_config.presence_penalty,
            "stop_sequences": self.agent_config.stop_sequences,
            "claude_version": self.agent_config.claude_version,
            "claude_safety_level": self.agent_config.claude_safety_level,
            "system_prompt": self.agent_config.system_prompt[:100] + "..." if len(self.agent_config.system_prompt) > 100 else self.agent_config.system_prompt,
            "system_prompt_length": len(self.agent_config.system_prompt),
            "retry_attempts": self.agent_config.retry_attempts,
            "retry_delay": self.agent_config.retry_delay,
            "enable_streaming": self.agent_config.enable_streaming,
            "max_prompt_length": self.agent_config.max_prompt_length,
            "enable_content_filter": self.agent_config.enable_content_filter,
            "context_window_size": self.agent_config.context_window_size,
            "preserve_conversation": self.agent_config.preserve_conversation,
            "log_requests": self.agent_config.log_requests,
            "log_responses": self.agent_config.log_responses,
            "log_token_usage": self.agent_config.log_token_usage,
            "enable_response_cache": self.agent_config.enable_response_cache,
            "cache_ttl_seconds": self.agent_config.cache_ttl_seconds
        }
    
    def update_agent_temperature(self, new_temperature: float) -> bool:
        """Actualizar temperatura del agente en tiempo de ejecución"""
        try:
            if not 0.0 <= new_temperature <= 2.0:
                logger.warning(f"Temperatura fuera de rango (0-2): {new_temperature}")
                return False
            
            old_temp = self.agent_config.temperature
            self.agent_config.temperature = new_temperature
            
            # Forzar recreación del agente en el próximo uso
            self.agent = None
            
            logger.info(f"🌡️ Temperatura actualizada: {old_temp} → {new_temperature}")
            agent_logger.info(f"TEMP_UPDATE | Old: {old_temp} | New: {new_temperature}")
            
            return True
        except Exception as e:
            logger.error(f"Error actualizando temperatura: {e}")
            return False
    
    def update_agent_max_tokens(self, new_max_tokens: int) -> bool:
        """Actualizar max_tokens del agente en tiempo de ejecución"""
        try:
            if new_max_tokens <= 0:
                logger.warning(f"max_tokens debe ser positivo: {new_max_tokens}")
                return False
            
            old_tokens = self.agent_config.max_tokens
            self.agent_config.max_tokens = new_max_tokens
            
            # Forzar recreación del agente en el próximo uso
            self.agent = None
            
            logger.info(f"📏 Max tokens actualizado: {old_tokens} → {new_max_tokens}")
            agent_logger.info(f"TOKENS_UPDATE | Old: {old_tokens} | New: {new_max_tokens}")
            
            return True
        except Exception as e:
            logger.error(f"Error actualizando max_tokens: {e}")
            return False