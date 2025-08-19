import asyncio
import re
import uuid
import traceback
from typing import Any, Dict, List, Optional, Union
from mcp.server.fastmcp import FastMCP
import os
import logging
from dotenv import load_dotenv
from datetime import datetime, timedelta
import asyncpg

# Importar servicio SMS
import sms_service

# Configurar logging con manejo de errores para Docker
log_level = os.getenv("LOG_LEVEL", "DEBUG").upper()

# Configurar handlers de logging con manejo de errores
handlers = [logging.StreamHandler()]
try:
    # Intentar crear file handler solo si es posible
    file_handler = logging.FileHandler('poc_asistente.log', encoding='utf-8')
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

# Diccionario para almacenar OTPs con timestamp de expiración
OTPs = {}
OTP_EXPIRY_MINUTES = 5  # OTP expira en 5 minutos

# Cargar variables de entorno
load_dotenv()

class PostgreSQLConfig:
    """Configuración de conexión a PostgreSQL"""
    
    def __init__(self):
        self.host = os.getenv("POSTGRES_HOST", "postgres")
        self.port = int(os.getenv("POSTGRES_PORT", "5432"))
        self.database = os.getenv("POSTGRES_DB", "postgres")
        self.user = os.getenv("POSTGRES_USER", "postgres")
        self.password = os.getenv("POSTGRES_PASSWORD", "POC123*")
        self.schema = os.getenv("POSTGRES_SCHEMA", "public")
        
        # Validar configuración requerida
        if not all([self.database, self.user, self.password]):
            raise ValueError("POSTGRES_DB, POSTGRES_USER y POSTGRES_PASSWORD son requeridos")
        
        self.connection_string = f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"
        
        logger.info(f"📊 Configuración PostgreSQL: {self.host}:{self.port}/{self.database} (schema: {self.schema})")

class DatabaseManager:
    """Manager para operaciones CRUD genéricas y administración de tablas en PostgreSQL"""
    
    def __init__(self, config: PostgreSQLConfig):
        self.config = config
        self.connection_pool = None
        
    async def initialize(self):
        """Inicializar pool de conexiones"""
        try:
            # Crear pool de conexiones solo si no existe
            if self.connection_pool is None:
                self.connection_pool = await asyncpg.create_pool(
                    self.config.connection_string,
                    min_size=1,
                    max_size=10,
                    command_timeout=60
                )
                logger.info("✅ Pool de conexiones PostgreSQL creado")
            
        except Exception as e:
            logger.error(f"❌ Error inicializando PostgreSQL: {e}")
            raise
    
    async def close(self):
        """Cerrar pool de conexiones"""
        if self.connection_pool:
            await self.connection_pool.close()
            self.connection_pool = None
            logger.info("✅ Pool de conexiones PostgreSQL cerrado")
    
    async def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Obtener usuario por ID"""
        transaction_id = str(uuid.uuid4())[:8]
        logger.info(f"[{transaction_id}] Iniciando consulta de usuario: {user_id}")
        
        try:
            async with self.connection_pool.acquire() as connection:
                logger.info(f"[{transaction_id}] Ejecutando query: SELECT nombre, apellido, usuario, identificacion, email, phone FROM usuarios WHERE identificacion = '{user_id}'")
                
                result = await connection.fetchrow(
                    "SELECT nombre, apellido, usuario, identificacion, email, phone FROM usuarios WHERE identificacion = $1", 
                    user_id
                )
                
                if result:
                    user_data = dict(result)
                    logger.info(f"[{transaction_id}] Usuario encontrado: {user_data}")
                    return user_data
                else:
                    logger.warning(f"[{transaction_id}] Usuario no encontrado: {user_id}")
                    return None
                    
        except Exception as e:
            logger.error(f"[{transaction_id}] ❌ Error consultando usuario {user_id}: {e}")
            raise
    
    async def update_user(self, user_id: str, update_data: Dict[str, Any]) -> Dict[str, Any]:
        """Actualizar datos del usuario por ID"""
        transaction_id = str(uuid.uuid4())[:8]
        
        try:
            logger.info(f"[{transaction_id}] === INICIO DB UPDATE_USER ===")
            logger.info(f"[{transaction_id}] user_id: {user_id} (tipo: {type(user_id)})")
            logger.info(f"[{transaction_id}] update_data: {update_data} (tipo: {type(update_data)})")
            
            if not update_data:
                logger.warning(f"[{transaction_id}] No se proporcionaron datos para actualizar")
                return {"result": False, "message": "No se proporcionaron datos para actualizar"}

            # Validar que los campos existen en la tabla
            valid_fields = {"nombre", "apellido", "usuario", "email", "phone"}
            logger.info(f"[{transaction_id}] Campos válidos: {valid_fields}")
            logger.info(f"[{transaction_id}] Campos recibidos: {set(update_data.keys())}")
            
            invalid_fields = set(update_data.keys()) - valid_fields
            if invalid_fields:
                logger.error(f"[{transaction_id}] Campos inválidos: {invalid_fields}")
                return {"result": False, "message": f"Campos inválidos: {', '.join(invalid_fields)}"}

            # Verificar conexión del pool
            if not self.connection_pool:
                logger.error(f"[{transaction_id}] Pool de conexiones no está disponible")
                return {"result": False, "message": "Error de conexión a la base de datos"}

            # Construir la consulta SQL dinámicamente
            set_clauses = []
            values = [user_id]  # El primer valor es el user_id
            
            logger.info(f"[{transaction_id}] Construyendo query SQL...")
            for idx, (key, value) in enumerate(update_data.items(), start=2):
                set_clauses.append(f"{key} = ${idx}")
                values.append(value)
                logger.info(f"[{transaction_id}] Agregando: {key} = ${idx} (valor: {value})")
            
            set_clause = ", ".join(set_clauses)
            query = f"UPDATE usuarios SET {set_clause} WHERE identificacion = $1"
            
            logger.info(f"[{transaction_id}] Query construida: {query}")
            logger.info(f"[{transaction_id}] Valores para query: {values}")
            
            async with self.connection_pool.acquire() as connection:
                logger.info(f"[{transaction_id}] Conexión adquirida del pool")
                
                # Verificar que el usuario existe antes de actualizar
                logger.info(f"[{transaction_id}] Verificando existencia del usuario...")
                user_exists = await connection.fetchval(
                    "SELECT COUNT(*) FROM usuarios WHERE identificacion = $1", 
                    user_id
                )
                logger.info(f"[{transaction_id}] Usuario existe: {user_exists}")
                
                if user_exists == 0:
                    logger.warning(f"[{transaction_id}] Usuario {user_id} no existe")
                    return {"result": False, "message": "Usuario no encontrado"}
                
                # Ejecutar la actualización
                logger.info(f"[{transaction_id}] Ejecutando actualización...")
                result = await connection.execute(query, *values)
                
                logger.info(f"[{transaction_id}] Resultado de la actualización: {result}")
                logger.info(f"[{transaction_id}] Tipo del resultado: {type(result)}")
                
                # Verificar si se actualizó algún registro
                if result == "UPDATE 1":
                    logger.info(f"[{transaction_id}] ✅ Usuario {user_id} actualizado exitosamente")
                    return {"result": True, "message": "Actualización exitosa"}
                else:
                    logger.warning(f"[{transaction_id}] ⚠️ Resultado inesperado: {result}")
                    return {"result": False, "message": f"Resultado inesperado de la actualización: {result}"}
                    
        except Exception as e:
            logger.error(f"[{transaction_id}] ❌ EXCEPCIÓN en update_user: {str(e)}")
            logger.error(f"[{transaction_id}] Tipo de excepción: {type(e)}")
            logger.error(f"[{transaction_id}] Traceback completo: {traceback.format_exc()}")
            return {"result": False, "message": f"Error al actualizar usuario: {str(e)}"}

    async def update_user_password(self, user_id: str, new_password: str) -> Dict[str, Any]:
        """Actualizar campo contraseña de la tabla usuarios según el ID"""
        transaction_id = str(uuid.uuid4())[:8]
        logger.info(f"[{transaction_id}] Iniciando actualización de contraseña para usuario: {user_id}")
        
        try:
            async with self.connection_pool.acquire() as connection:
                # Verificar que el usuario existe
                user_exists = await connection.fetchval(
                    "SELECT COUNT(*) FROM usuarios WHERE identificacion = $1", 
                    user_id
                )
                
                if user_exists == 0:
                    logger.warning(f"[{transaction_id}] Usuario {user_id} no existe")
                    return {"result": False, "message": "Usuario no encontrado"}
                
                # Actualizar la contraseña
                result = await connection.execute(
                    "UPDATE usuarios SET contrasena = $1 WHERE identificacion = $2",
                    new_password, user_id
                )
                
                logger.info(f"[{transaction_id}] Resultado de actualización de contraseña: {result}")
                
                if result == "UPDATE 1":
                    logger.info(f"[{transaction_id}] ✅ Contraseña actualizada exitosamente para usuario {user_id}")
                    return {"result": True, "message": "Contraseña actualizada exitosamente"}
                else:
                    logger.warning(f"[{transaction_id}] ⚠️ No se actualizó la contraseña para usuario {user_id}")
                    return {"result": False, "message": "No se pudo actualizar la contraseña"}
                    
        except Exception as e:
            logger.error(f"[{transaction_id}] ❌ Error actualizando contraseña para usuario {user_id}: {e}")
            return {"result": False, "message": f"Error al actualizar contraseña: {str(e)}"}

def validate_password(password: str) -> Dict[str, Any]:
    """Validar formato de contraseña"""
    pattern = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])[A-Za-z\d@$!%*?&]{8,15}$'
    
    if not re.match(pattern, password):
        return {
            "valid": False,
            "message": "La contraseña debe tener entre 8 y 15 caracteres, incluyendo al menos una letra mayúscula, una letra minúscula, un número y un carácter especial (@$!%*?&)."
        }
    
    return {"valid": True, "message": "Contraseña válida"}

def validate_otp(user_id: str, otp: str) -> Dict[str, Any]:
    """Validar OTP y verificar expiración"""
    if user_id not in OTPs:
        return {"valid": False, "message": "OTP no encontrado o expirado"}
    
    stored_otp_data = OTPs[user_id]
    stored_otp = stored_otp_data["code"]
    expiry_time = stored_otp_data["expiry"]
    
    # Verificar si el OTP ha expirado
    if datetime.now() > expiry_time:
        del OTPs[user_id]  # Eliminar OTP expirado
        return {"valid": False, "message": "OTP expirado"}
    
    # Verificar si el OTP coincide
    if stored_otp != otp:
        return {"valid": False, "message": "OTP inválido"}
    
    return {"valid": True, "message": "OTP válido"}

def cleanup_expired_otps():
    """Limpiar OTPs expirados"""
    current_time = datetime.now()
    expired_users = [
        user_id for user_id, otp_data in OTPs.items() 
        if current_time > otp_data["expiry"]
    ]
    
    for user_id in expired_users:
        del OTPs[user_id]
        logger.info(f"OTP expirado eliminado para usuario: {user_id}")

# Inicializar configuración y manager
try:
    config = PostgreSQLConfig()
    db_manager = DatabaseManager(config)
except Exception as e:
    logger.error(f"❌ Error en configuración: {e}")
    raise

mcp = FastMCP("Asistente usuarios", "Users v1.0")

@mcp.tool()
async def create_user_otp(user_id: str) -> dict[str, Any]:
    """Crear OTP para un usuario por su ID"""
    transaction_id = str(uuid.uuid4())[:8]
    logger.info(f"[{transaction_id}] Iniciando creación de OTP para usuario: {user_id}")
    
    try:
        # Limpiar OTPs expirados
        cleanup_expired_otps()
        
        await db_manager.initialize()
        user = await db_manager.get_user_by_id(user_id)
        
        if not user:
            logger.warning(f"[{transaction_id}] Usuario no encontrado: {user_id}")
            return {"error": "Usuario no encontrado"}
        
        if not user.get("phone"):
            logger.warning(f"[{transaction_id}] Usuario {user_id} no tiene número de teléfono")
            return {"error": "Número de teléfono no encontrado, no es posible generar OTP"}
        
        # Generar OTP de 6 dígitos
        otp = str(datetime.now().timestamp()).replace('.', '')[-6:]
        expiry_time = datetime.now() + timedelta(minutes=OTP_EXPIRY_MINUTES)
        
        # Guardar OTP con tiempo de expiración
        OTPs[user_id] = {
            "code": otp,
            "expiry": expiry_time
        }
        
        logger.info(f"[{transaction_id}] OTP generado para usuario {user_id}: {otp} (expira: {expiry_time})")
        
        # Enviar SMS
        try:
            sms_service.sendMessage(user["phone"], f"Su OTP es: {otp}. Válido por {OTP_EXPIRY_MINUTES} minutos.")
            logger.info(f"[{transaction_id}] ✅ SMS enviado a {user['phone']}")
        except Exception as sms_error:
            logger.error(f"[{transaction_id}] ❌ Error enviando SMS: {sms_error}")
            return {"error": f"Error enviando SMS: {str(sms_error)}"}
        
        return {"message": f"Código OTP enviado al teléfono {user['phone'][-4:].rjust(len(user['phone']), '*')}"}
        
    except Exception as e:
        logger.error(f"[{transaction_id}] ❌ Error creando OTP: {e}")
        return {"error": f"Error interno: {str(e)}"}

@mcp.tool()
async def identify_user(user_id: str) -> dict[str, Any]:
    """Identificar un usuario por su ID"""
    transaction_id = str(uuid.uuid4())[:8]
    logger.info(f"[{transaction_id}] Iniciando identificación de usuario: {user_id}")
    
    try:
        await db_manager.initialize()
        user = await db_manager.get_user_by_id(user_id)
        
        if not user:
            logger.warning(f"[{transaction_id}] Usuario no encontrado: {user_id}")
            return {"error": "Usuario no encontrado"}
        
        logger.info(f"[{transaction_id}] ✅ Usuario identificado exitosamente: {user_id}")
        return {"user": user}
        
    except Exception as e:
        logger.error(f"[{transaction_id}] ❌ Error identificando usuario: {e}")
        return {"error": f"Error interno: {str(e)}"}

@mcp.tool()
async def update_user_password(user_id: str, new_password: str, otp: str) -> dict[str, Any]:
    """Actualizar la contraseña de un usuario por su ID, los parámetros de nueva contraseña y OTP son obligatorios"""
    transaction_id = str(uuid.uuid4())[:8]
    logger.info(f"[{transaction_id}] Iniciando actualización de contraseña para usuario: {user_id}")
    
    try:
        # Validar contraseña
        password_validation = validate_password(new_password)
        if not password_validation["valid"]:
            logger.warning(f"[{transaction_id}] Contraseña inválida para usuario {user_id}")
            return {"error": password_validation["message"]}
        
        # Validar OTP
        otp_validation = validate_otp(user_id, otp)
        if not otp_validation["valid"]:
            logger.warning(f"[{transaction_id}] OTP inválido para usuario {user_id}")
            return {"error": otp_validation["message"]}
        
        await db_manager.initialize()
        result = await db_manager.update_user_password(user_id, new_password)
        
        if result["result"]:
            # Eliminar OTP después de usarlo exitosamente
            if user_id in OTPs:
                del OTPs[user_id]
                logger.info(f"[{transaction_id}] OTP eliminado para usuario {user_id}")
            
            logger.info(f"[{transaction_id}] ✅ Contraseña actualizada exitosamente para usuario {user_id}")
            return {"success": True, "message": "Contraseña actualizada exitosamente"}
        else:
            logger.error(f"[{transaction_id}] Error actualizando contraseña: {result['message']}")
            return {"error": result["message"]}
            
    except Exception as e:
        logger.error(f"[{transaction_id}] ❌ Error en actualización de contraseña: {e}")
        return {"error": f"Error interno: {str(e)}"}

@mcp.tool()
async def update_user_en(
    user_id: str, 
    otp: str,
    name: str = '',
    surname: str = '',
    username: str = '',
    email: str = '',
    phone: str = ''
) -> dict[str, Any]:
    """
    Actualizar los datos de un usuario por su ID (versión con campos en inglés).
    Solo se actualizarán los campos que tengan valores no vacíos.
    
    Parámetros:
    - user_id: ID del usuario (requerido)
    - otp: Código OTP (requerido) 
    - name: Nombre del usuario (opcional)
    - surname: Apellido del usuario (opcional)
    - username: Nombre de usuario (opcional)
    - email: Email del usuario (opcional)
    - phone: Teléfono del usuario (opcional)
    """
    # Mapear campos en inglés a español y llamar la función principal
    return await update_user(
        user_id=user_id,
        otp=otp,
        nombre=name,
        apellido=surname, 
        usuario=username,
        email=email,
        phone=phone
    )

@mcp.tool()
async def update_user(
    user_id: str, 
    otp: str,
    nombre: str = '',
    apellido: str = '',
    usuario: str = '',
    email: str = '',
    phone: str = ''
) -> dict[str, Any]:
    """
    Actualizar los datos de un usuario por su ID.
    Solo se actualizarán los campos que tengan valores no vacíos.
    
    Parámetros:
    - user_id: ID del usuario (requerido)
    - otp: Código OTP (requerido)
    - nombre: Nombre del usuario (opcional)
    - apellido: Apellido del usuario (opcional)
    - usuario: Nombre de usuario (opcional)
    - email: Email del usuario (opcional)
    - phone: Teléfono del usuario (opcional)
    """
    transaction_id = str(uuid.uuid4())[:8]
    
    try:
        logger.info(f"[{transaction_id}] === INICIO ACTUALIZACIÓN USUARIO ===")
        logger.info(f"[{transaction_id}] Usuario: {user_id}")
        logger.info(f"[{transaction_id}] OTP recibido: {otp}")
        logger.info(f"[{transaction_id}] Campos recibidos:")
        logger.info(f"[{transaction_id}]   - nombre: '{nombre}'")
        logger.info(f"[{transaction_id}]   - apellido: '{apellido}'")
        logger.info(f"[{transaction_id}]   - usuario: '{usuario}'")
        logger.info(f"[{transaction_id}]   - email: '{email}'")
        logger.info(f"[{transaction_id}]   - phone: '{phone}'")
        
        # Construir diccionario solo con campos que tienen valores
        update_data = {}
        
        if nombre.strip():
            update_data['nombre'] = nombre.strip()
        if apellido.strip():
            update_data['apellido'] = apellido.strip()
        if usuario.strip():
            update_data['usuario'] = usuario.strip()
        if email.strip():
            update_data['email'] = email.strip()
        if phone.strip():
            update_data['phone'] = phone.strip()
        
        logger.info(f"[{transaction_id}] Datos filtrados para actualizar: {update_data}")
        
        if not update_data:
            logger.warning(f"[{transaction_id}] No se proporcionaron datos válidos para actualizar")
            return {"error": "No se proporcionaron datos válidos para actualizar. Todos los campos están vacíos."}
        
        # Validaciones adicionales si es necesario
        if 'email' in update_data:
            email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
            if not re.match(email_pattern, update_data['email']):
                logger.warning(f"[{transaction_id}] Email inválido: {update_data['email']}")
                return {"error": "El formato del email es inválido"}
        
        if 'phone' in update_data:
            # Validar que el teléfono solo contenga números, espacios, guiones y paréntesis
            phone_pattern = r'^[\d\s\-\(\)\+]+'
            if not re.match(phone_pattern, update_data['phone']):
                logger.warning(f"[{transaction_id}] Teléfono inválido: {update_data['phone']}")
                return {"error": "El formato del teléfono es inválido"}
        
        # Validar OTP
        logger.info(f"[{transaction_id}] Validando OTP...")
        otp_validation = validate_otp(user_id, otp)
        logger.info(f"[{transaction_id}] Resultado validación OTP: {otp_validation}")
        
        if not otp_validation["valid"]:
            logger.warning(f"[{transaction_id}] OTP inválido para usuario {user_id}: {otp_validation['message']}")
            return {"error": otp_validation["message"]}
        
        logger.info(f"[{transaction_id}] OTP válido, inicializando conexión DB...")
        await db_manager.initialize()
        
        logger.info(f"[{transaction_id}] Llamando db_manager.update_user...")
        result = await db_manager.update_user(user_id, update_data)
        logger.info(f"[{transaction_id}] Resultado de db_manager.update_user: {result}")
        
        if result.get("result"):
            # Eliminar OTP después de usarlo exitosamente
            if user_id in OTPs:
                del OTPs[user_id]
                logger.info(f"[{transaction_id}] OTP eliminado para usuario {user_id}")
            
            # Crear mensaje detallado de qué se actualizó
            updated_fields = list(update_data.keys())
            logger.info(f"[{transaction_id}] ✅ Datos actualizados exitosamente para usuario {user_id}")
            return {
                "success": True, 
                "message": f"Datos actualizados exitosamente. Campos actualizados: {', '.join(updated_fields)}",
                "updated_fields": updated_fields
            }
        else:
            logger.error(f"[{transaction_id}] Error actualizando datos: {result.get('message', 'Error desconocido')}")
            return {"error": result.get("message", "Error desconocido al actualizar usuario")}
            
    except Exception as e:
        logger.error(f"[{transaction_id}] ❌ EXCEPCIÓN en actualización de datos: {str(e)}")
        logger.error(f"[{transaction_id}] Tipo de excepción: {type(e)}")
        logger.error(f"[{transaction_id}] Traceback completo: {traceback.format_exc()}")
        return {"error": f"Error interno: {str(e)}"}

if __name__ == "__main__":
    # Inicialización y ejecución del servidor
    mcp.run(transport='stdio')