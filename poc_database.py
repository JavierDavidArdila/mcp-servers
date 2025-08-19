#!/usr/bin/env python3
"""
MCP Server para operaciones CRUD genéricas en PostgreSQL
Proof of Concept para manejo de cualquier tabla en base de datos PostgreSQL

Variables de entorno requeridas:
- POSTGRES_HOST: Host de la base de datos
- POSTGRES_PORT: Puerto (default: 5432)
- POSTGRES_DB: Nombre de la base de datos
- POSTGRES_USER: Usuario de conexión
- POSTGRES_PASSWORD: Contraseña de conexión
- POSTGRES_SCHEMA: Esquema (default: public)
"""

import asyncio
import logging
import os
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Union
import asyncpg
from dotenv import load_dotenv

# MCP imports
import mcp.types as types
from mcp.server import Server
from mcp.server.models import InitializationOptions
import mcp.server.stdio

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("poc_database_mcp")

# Cargar variables de entorno
load_dotenv()

class PostgreSQLConfig:
    """Configuración de conexión a PostgreSQL"""
    
    def __init__(self):
        self.host = os.getenv("POSTGRES_HOST", "postgres")
        self.port = int(os.getenv("POSTGRES_PORT", "5432"))
        self.database = os.getenv("POSTGRES_DB" ,"postgres")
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
            # Crear pool de conexiones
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
            logger.info("✅ Pool de conexiones PostgreSQL cerrado")
    
    # ============ FUNCIONES CRUD GENÉRICAS ============
    
    async def insert_record(self, table_name: str, data: Dict[str, Any], schema: str = None) -> Dict[str, Any]:
        """Insertar un registro en cualquier tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            # Construir query de inserción
            columns = list(data.keys())
            placeholders = [f"${i+1}" for i in range(len(columns))]
            values = list(data.values())
            
            query = f"""
            INSERT INTO {full_table_name} ({', '.join(columns)})
            VALUES ({', '.join(placeholders)})
            RETURNING *
            """
            
            async with self.connection_pool.acquire() as connection:
                row = await connection.fetchrow(query, *values)
                
                result = dict(row)
                # Convertir timestamps a ISO format
                for key, value in result.items():
                    if hasattr(value, 'isoformat'):
                        result[key] = value.isoformat()
                
                logger.info(f"✅ Registro insertado en {full_table_name}")
                return result
                
        except Exception as e:
            logger.error(f"❌ Error insertando en {table_name}: {e}")
            raise
    
    async def select_records(self, table_name: str, where_clause: str = None, where_params: List[Any] = None, 
                           limit: int = 100, offset: int = 0, order_by: str = None, schema: str = None) -> List[Dict[str, Any]]:
        """Seleccionar registros de cualquier tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            # Construir query
            query = f"SELECT * FROM {full_table_name}"
            params = []
            
            if where_clause:
                query += f" WHERE {where_clause}"
                if where_params:
                    params.extend(where_params)
            
            if order_by:
                query += f" ORDER BY {order_by}"
            
            query += f" LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}"
            params.extend([limit, offset])
            
            async with self.connection_pool.acquire() as connection:
                rows = await connection.fetch(query, *params)
                
                results = []
                for row in rows:
                    result = dict(row)
                    # Convertir timestamps a ISO format
                    for key, value in result.items():
                        if hasattr(value, 'isoformat'):
                            result[key] = value.isoformat()
                    results.append(result)
                
                logger.info(f"✅ {len(results)} registros seleccionados de {full_table_name}")
                return results
                
        except Exception as e:
            logger.error(f"❌ Error seleccionando de {table_name}: {e}")
            raise
    
    async def update_records(self, table_name: str, data: Dict[str, Any], where_clause: str = None, 
                           where_params: List[Any] = None, schema: str = None) -> List[Dict[str, Any]]:
        """Actualizar registros en cualquier tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            if not data:
                raise ValueError("No hay datos para actualizar")
            
            # Construir query de actualización
            set_clauses = []
            params = []
            
            for i, (column, value) in enumerate(data.items(), 1):
                set_clauses.append(f"{column} = ${i}")
                params.append(value)
            
            query = f"UPDATE {full_table_name} SET {', '.join(set_clauses)}"
            
            if where_clause:
                # Ajustar números de parámetros para WHERE
                adjusted_where = where_clause
                if where_params:
                    for i, param in enumerate(where_params):
                        param_num = len(params) + i + 1
                        adjusted_where = adjusted_where.replace(f"${i+1}", f"${param_num}")
                    params.extend(where_params)
                
                query += f" WHERE {adjusted_where}"
            
            query += " RETURNING *"
            
            async with self.connection_pool.acquire() as connection:
                rows = await connection.fetch(query, *params)
                
                results = []
                for row in rows:
                    result = dict(row)
                    # Convertir timestamps a ISO format
                    for key, value in result.items():
                        if hasattr(value, 'isoformat'):
                            result[key] = value.isoformat()
                    results.append(result)
                
                logger.info(f"✅ {len(results)} registros actualizados en {full_table_name}")
                return results
                
        except Exception as e:
            logger.error(f"❌ Error actualizando {table_name}: {e}")
            raise
    
    async def delete_records(self, table_name: str, where_clause: str = None, where_params: List[Any] = None, 
                           schema: str = None) -> int:
        """Eliminar registros de cualquier tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            query = f"DELETE FROM {full_table_name}"
            params = []
            
            if where_clause:
                query += f" WHERE {where_clause}"
                if where_params:
                    params.extend(where_params)
            
            async with self.connection_pool.acquire() as connection:
                result = await connection.execute(query, *params)
                
                # Extraer número de filas afectadas
                deleted_count = int(result.split()[-1])
                
                logger.info(f"✅ {deleted_count} registros eliminados de {full_table_name}")
                return deleted_count
                
        except Exception as e:
            logger.error(f"❌ Error eliminando de {table_name}: {e}")
            raise
    
    async def count_records(self, table_name: str, where_clause: str = None, where_params: List[Any] = None, 
                          schema: str = None) -> int:
        """Contar registros en cualquier tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            query = f"SELECT COUNT(*) FROM {full_table_name}"
            params = []
            
            if where_clause:
                query += f" WHERE {where_clause}"
                if where_params:
                    params.extend(where_params)
            
            async with self.connection_pool.acquire() as connection:
                count = await connection.fetchval(query, *params)
                
                logger.info(f"✅ {count} registros contados en {full_table_name}")
                return count
                
        except Exception as e:
            logger.error(f"❌ Error contando {table_name}: {e}")
            raise
    
    # ============ FUNCIONES DE ADMINISTRACIÓN DE TABLAS ============
    
    async def create_table(self, table_name: str, columns: List[Dict[str, Any]], schema: str = None) -> Dict[str, Any]:
        """Crear una nueva tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            # Construir la definición de columnas
            column_definitions = []
            for col in columns:
                col_name = col["name"]
                col_type = col["type"]
                nullable = col.get("nullable", True)
                default = col.get("default")
                primary_key = col.get("primary_key", False)
                unique = col.get("unique", False)
                
                col_def = f"{col_name} {col_type}"
                
                if primary_key:
                    col_def += " PRIMARY KEY"
                if not nullable and not primary_key:
                    col_def += " NOT NULL"
                if unique and not primary_key:
                    col_def += " UNIQUE"
                if default and not primary_key:
                    col_def += f" DEFAULT {default}"
                
                column_definitions.append(col_def)
            
            # Crear SQL de creación de tabla
            create_sql = f"CREATE TABLE {full_table_name} ({', '.join(column_definitions)})"
            
            async with self.connection_pool.acquire() as connection:
                await connection.execute(create_sql)
                
                result = {
                    "table_name": full_table_name,
                    "columns": columns,
                    "created": True,
                    "sql": create_sql
                }
                
                logger.info(f"✅ Tabla creada: {full_table_name}")
                return result
                
        except Exception as e:
            logger.error(f"❌ Error creando tabla {table_name}: {e}")
            raise
    
    async def modify_table(self, table_name: str, action: str, column: Dict[str, Any], schema: str = None) -> Dict[str, Any]:
        """Modificar tabla (ADD o DROP columna)"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            if action.upper() == "ADD":
                col_name = column["name"]
                col_type = column["type"]
                nullable = column.get("nullable", True)
                default = column.get("default")
                unique = column.get("unique", False)
                
                col_def = f"{col_name} {col_type}"
                if not nullable:
                    col_def += " NOT NULL"
                if unique:
                    col_def += " UNIQUE"
                if default:
                    col_def += f" DEFAULT {default}"
                
                modify_sql = f"ALTER TABLE {full_table_name} ADD COLUMN {col_def}"
                
            elif action.upper() == "DROP":
                col_name = column["name"]
                cascade = column.get("cascade", False)
                cascade_clause = " CASCADE" if cascade else " RESTRICT"
                modify_sql = f"ALTER TABLE {full_table_name} DROP COLUMN {col_name}{cascade_clause}"
                
            else:
                raise ValueError(f"Acción no soportada: {action}. Use 'ADD' o 'DROP'")
            
            async with self.connection_pool.acquire() as connection:
                await connection.execute(modify_sql)
                
                result = {
                    "table_name": full_table_name,
                    "action": action.upper(),
                    "column": column,
                    "modified": True,
                    "sql": modify_sql
                }
                
                logger.info(f"✅ Tabla modificada: {full_table_name} - {action.upper()} {column.get('name', '')}")
                return result
                
        except Exception as e:
            logger.error(f"❌ Error modificando tabla {table_name}: {e}")
            raise
    
    async def list_tables(self, schema: str = None) -> List[Dict[str, Any]]:
        """Listar todas las tablas en el esquema"""
        try:
            schema_name = schema or self.config.schema
            
            query = """
            SELECT 
                schemaname as schema,
                tablename as table_name,
                tableowner as owner,
                hasindexes as has_indexes,
                hasrules as has_rules,
                hastriggers as has_triggers
            FROM pg_tables 
            WHERE schemaname = $1
            ORDER BY tablename
            """
            
            async with self.connection_pool.acquire() as connection:
                rows = await connection.fetch(query, schema_name)
                
                tables = [dict(row) for row in rows]
                
                logger.info(f"✅ {len(tables)} tablas encontradas en esquema {schema_name}")
                return tables
                
        except Exception as e:
            logger.error(f"❌ Error listando tablas: {e}")
            raise
    
    async def describe_table(self, table_name: str, schema: str = None) -> Dict[str, Any]:
        """Describir estructura de una tabla"""
        try:
            schema_name = schema or self.config.schema
            
            query = """
            SELECT 
                column_name,
                data_type,
                is_nullable,
                column_default,
                character_maximum_length,
                numeric_precision,
                numeric_scale
            FROM information_schema.columns 
            WHERE table_schema = $1 AND table_name = $2
            ORDER BY ordinal_position
            """
            
            async with self.connection_pool.acquire() as connection:
                rows = await connection.fetch(query, schema_name, table_name)
                
                if not rows:
                    return {"error": f"Tabla {schema_name}.{table_name} no encontrada"}
                
                columns = []
                for row in rows:
                    col_info = dict(row)
                    columns.append(col_info)
                
                # Obtener índices
                indexes_query = """
                SELECT 
                    indexname as index_name,
                    indexdef as index_definition
                FROM pg_indexes 
                WHERE schemaname = $1 AND tablename = $2
                """
                
                index_rows = await connection.fetch(indexes_query, schema_name, table_name)
                indexes = [dict(row) for row in index_rows]
                
                result = {
                    "schema": schema_name,
                    "table_name": table_name,
                    "columns": columns,
                    "indexes": indexes,
                    "full_name": f"{schema_name}.{table_name}"
                }
                
                logger.info(f"✅ Tabla descrita: {schema_name}.{table_name} ({len(columns)} columnas)")
                return result
                
        except Exception as e:
            logger.error(f"❌ Error describiendo tabla {table_name}: {e}")
            raise
    
    async def drop_table(self, table_name: str, schema: str = None, cascade: bool = False) -> Dict[str, Any]:
        """Eliminar una tabla"""
        try:
            schema_name = schema or self.config.schema
            full_table_name = f"{schema_name}.{table_name}"
            
            cascade_clause = " CASCADE" if cascade else " RESTRICT"
            drop_sql = f"DROP TABLE {full_table_name}{cascade_clause}"
            
            async with self.connection_pool.acquire() as connection:
                await connection.execute(drop_sql)
                
                result = {
                    "table_name": full_table_name,
                    "dropped": True,
                    "cascade": cascade,
                    "sql": drop_sql
                }
                
                logger.info(f"✅ Tabla eliminada: {full_table_name}")
                return result
                
        except Exception as e:
            logger.error(f"❌ Error eliminando tabla {table_name}: {e}")
            raise

# Inicializar configuración y manager
try:
    config = PostgreSQLConfig()
    db_manager = DatabaseManager(config)
except Exception as e:
    logger.error(f"❌ Error en configuración: {e}")
    raise

# Crear servidor MCP
app = Server("poc-database")

@app.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    """Listar herramientas CRUD disponibles"""
    return [
        # ============ HERRAMIENTAS CRUD GENÉRICAS ============
        types.Tool(
            name="insert_record",
            description="Insertar un nuevo registro en cualquier tabla",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "data": {
                        "type": "object",
                        "description": "Datos del registro a insertar (columna: valor)",
                        "additionalProperties": True
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name", "data"]
            }
        ),
        types.Tool(
            name="select_records",
            description="Seleccionar registros de cualquier tabla",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "where_clause": {
                        "type": "string",
                        "description": "Cláusula WHERE (opcional, ej: 'id = $1')"
                    },
                    "where_params": {
                        "type": "array",
                        "description": "Parámetros para la cláusula WHERE (opcional)",
                        "items": {"type": ["string", "number", "boolean", "null"]}
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Número máximo de registros (default: 100)",
                        "default": 100
                    },
                    "offset": {
                        "type": "integer",
                        "description": "Número de registros a saltar (default: 0)",
                        "default": 0
                    },
                    "order_by": {
                        "type": "string",
                        "description": "Cláusula ORDER BY (opcional, ej: 'created_at DESC')"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name"]
            }
        ),
        types.Tool(
            name="update_records",
            description="Actualizar registros en cualquier tabla",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "data": {
                        "type": "object",
                        "description": "Datos a actualizar (columna: nuevo_valor)",
                        "additionalProperties": True
                    },
                    "where_clause": {
                        "type": "string",
                        "description": "Cláusula WHERE para filtrar registros (ej: 'id = $1')"
                    },
                    "where_params": {
                        "type": "array",
                        "description": "Parámetros para la cláusula WHERE",
                        "items": {"type": ["string", "number", "boolean", "null"]}
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name", "data"]
            }
        ),
        types.Tool(
            name="delete_records",
            description="Eliminar registros de cualquier tabla",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "where_clause": {
                        "type": "string",
                        "description": "Cláusula WHERE para filtrar registros (ej: 'id = $1')"
                    },
                    "where_params": {
                        "type": "array",
                        "description": "Parámetros para la cláusula WHERE",
                        "items": {"type": ["string", "number", "boolean", "null"]}
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name"]
            }
        ),
        types.Tool(
            name="count_records",
            description="Contar registros en cualquier tabla",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "where_clause": {
                        "type": "string",
                        "description": "Cláusula WHERE para filtrar registros (opcional)"
                    },
                    "where_params": {
                        "type": "array",
                        "description": "Parámetros para la cláusula WHERE (opcional)",
                        "items": {"type": ["string", "number", "boolean", "null"]}
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name"]
            }
        ),
        # ============ HERRAMIENTAS DE ADMINISTRACIÓN DE TABLAS ============
        types.Tool(
            name="create_table",
            description="Crear una nueva tabla en la base de datos",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla"
                    },
                    "columns": {
                        "type": "array",
                        "description": "Lista de columnas con sus propiedades",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "description": "Nombre de la columna"},
                                "type": {"type": "string", "description": "Tipo de dato (VARCHAR, INTEGER, BOOLEAN, etc.)"},
                                "nullable": {"type": "boolean", "description": "Si permite NULL (default: true)", "default": True},
                                "default": {"type": "string", "description": "Valor por defecto (opcional)"},
                                "primary_key": {"type": "boolean", "description": "Si es clave primaria (default: false)", "default": False},
                                "unique": {"type": "boolean", "description": "Si debe ser único (default: false)", "default": False}
                            },
                            "required": ["name", "type"]
                        }
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema donde crear la tabla (opcional, usa el configurado por defecto)"
                    }
                },
                "required": ["table_name", "columns"]
            }
        ),
        types.Tool(
            name="modify_table",
            description="Modificar una tabla existente (agregar o eliminar columnas)",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla a modificar"
                    },
                    "action": {
                        "type": "string",
                        "enum": ["ADD", "DROP"],
                        "description": "Acción a realizar: ADD (agregar columna) o DROP (eliminar columna)"
                    },
                    "column": {
                        "type": "object",
                        "description": "Información de la columna",
                        "properties": {
                            "name": {"type": "string", "description": "Nombre de la columna"},
                            "type": {"type": "string", "description": "Tipo de dato (requerido para ADD)"},
                            "nullable": {"type": "boolean", "description": "Si permite NULL (para ADD)", "default": True},
                            "default": {"type": "string", "description": "Valor por defecto (para ADD)"},
                            "unique": {"type": "boolean", "description": "Si debe ser único (para ADD)", "default": False},
                            "cascade": {"type": "boolean", "description": "Usar CASCADE al eliminar (para DROP)", "default": False}
                        },
                        "required": ["name"]
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name", "action", "column"]
            }
        ),
        types.Tool(
            name="list_tables",
            description="Listar todas las tablas en un esquema",
            inputSchema={
                "type": "object",
                "properties": {
                    "schema": {
                        "type": "string",
                        "description": "Esquema a consultar (opcional, usa el configurado por defecto)"
                    }
                }
            }
        ),
        types.Tool(
            name="describe_table",
            description="Describir la estructura de una tabla (columnas, tipos, índices)",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla a describir"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    }
                },
                "required": ["table_name"]
            }
        ),
        types.Tool(
            name="drop_table",
            description="Eliminar una tabla de la base de datos",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla a eliminar"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Esquema de la tabla (opcional)"
                    },
                    "cascade": {
                        "type": "boolean",
                        "description": "Usar CASCADE para eliminar dependencias (default: false)",
                        "default": False
                    }
                },
                "required": ["table_name"]
            }
        )
    ]

@app.call_tool()
async def handle_call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    """Manejar llamadas a herramientas CRUD"""
    try:
        # Asegurar que el manager esté inicializado
        if not db_manager.connection_pool:
            await db_manager.initialize()
        
# ============ HANDLERS CRUD GENÉRICOS ============
        if name == "insert_record":
            result = await db_manager.insert_record(
                table_name=arguments["table_name"],
                data=arguments["data"],
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Registro insertado exitosamente:\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "select_records":
            result = await db_manager.select_records(
                table_name=arguments["table_name"],
                where_clause=arguments.get("where_clause"),
                where_params=arguments.get("where_params"),
                limit=arguments.get("limit", 100),
                offset=arguments.get("offset", 0),
                order_by=arguments.get("order_by"),
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Registros encontrados ({len(result)}):\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "update_records":
            result = await db_manager.update_records(
                table_name=arguments["table_name"],
                data=arguments["data"],
                where_clause=arguments.get("where_clause"),
                where_params=arguments.get("where_params"),
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Registros actualizados ({len(result)}):\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "delete_records":
            result = await db_manager.delete_records(
                table_name=arguments["table_name"],
                where_clause=arguments.get("where_clause"),
                where_params=arguments.get("where_params"),
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Registros eliminados exitosamente: {result}"
            )]
        
        elif name == "count_records":
            result = await db_manager.count_records(
                table_name=arguments["table_name"],
                where_clause=arguments.get("where_clause"),
                where_params=arguments.get("where_params"),
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Total de registros: {result}"
            )]
        
        # ============ HANDLERS DE ADMINISTRACIÓN DE TABLAS ============
        elif name == "create_table":
            result = await db_manager.create_table(
                table_name=arguments["table_name"],
                columns=arguments["columns"],
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Tabla creada exitosamente:\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "modify_table":
            result = await db_manager.modify_table(
                table_name=arguments["table_name"],
                action=arguments["action"],
                column=arguments["column"],
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Tabla modificada exitosamente:\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "list_tables":
            result = await db_manager.list_tables(
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Tablas encontradas ({len(result)}):\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "describe_table":
            result = await db_manager.describe_table(
                table_name=arguments["table_name"],
                schema=arguments.get("schema")
            )
            return [types.TextContent(
                type="text",
                text=f"Estructura de la tabla:\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        elif name == "drop_table":
            result = await db_manager.drop_table(
                table_name=arguments["table_name"],
                schema=arguments.get("schema"),
                cascade=arguments.get("cascade", False)
            )
            return [types.TextContent(
                type="text",
                text=f"Tabla eliminada exitosamente:\n{json.dumps(result, indent=2, ensure_ascii=False)}"
            )]
        
        else:
            return [types.TextContent(
                type="text",
                text=f"Herramienta desconocida: {name}"
            )]
    
    except ValueError as e:
        logger.error(f"❌ Error de validación en {name}: {e}")
        return [types.TextContent(
            type="text",
            text=f"Error de validación: {str(e)}"
        )]
    except Exception as e:
        logger.error(f"❌ Error ejecutando {name}: {e}")
        return [types.TextContent(
            type="text",
            text=f"Error ejecutando operación: {str(e)}"
        )]

async def main():
    """Función principal para ejecutar el servidor MCP"""
    try:
        # Inicializar el manager al arrancar
        await db_manager.initialize()
        logger.info("🚀 Servidor MCP Database CRUD genérico iniciado")
        
        # Ejecutar servidor
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await app.run(
                read_stream, 
                write_stream, 
                InitializationOptions(
                    server_name="poc-database",
                    server_version="1.0.0",
                    capabilities=types.ServerCapabilities(
                        tools=types.ToolsCapability(listChanged=False)
                    )
                )
            )
    except Exception as e:
        logger.error(f"❌ Error iniciando servidor MCP: {e}")
        raise
    finally:
        # Cleanup
        await db_manager.close()

if __name__ == "__main__":
    asyncio.run(main())