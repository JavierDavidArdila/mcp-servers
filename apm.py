#!/usr/bin/env python3
"""
Servidor MCP para monitorear aplicaciones en Elastic APM usando FastMCP
Compatible con Elastic APM v8.16.4
"""

import json
import os
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from mcp.server.fastmcp import FastMCP

# Configuración
ELASTIC_BASE_URL = os.getenv("ELASTIC_BASE_URL", "https://100.69.7.130:9200")
ELASTIC_API_KEY = os.getenv("ELASTIC_API_KEY", "X0ltTkRwZ0IyLVdOLXROcXoxSU06eTcyWng1Ym1Rb0dkWmNCZUJHVUJUUQ==")

if not ELASTIC_API_KEY:
    raise ValueError("ELASTIC_API_KEY environment variable is required")

ELASTIC_VERIFY_SSL = os.getenv("ELASTIC_VERIFY_SSL", "false").lower() == "true"
ELASTIC_TIMEOUT = int(os.getenv("ELASTIC_TIMEOUT", "30"))

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("elastic-apm-mcp")

class ElasticAPMClient:
    """Cliente para interactuar con Elastic APM"""
    
    def __init__(self, base_url: str, api_key: str, verify_ssl: bool = True, timeout: int = 30):
        self.base_url = base_url
        self.headers = {
            "Authorization": f"ApiKey {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "MCP-APM-Monitor/1.0.0"
        }
        self.client = httpx.AsyncClient(
            headers=self.headers,
            verify=verify_ssl,
            timeout=timeout,
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
        )
    
    async def test_connection(self) -> Dict[str, Any]:
        """Probar conexión con Elastic"""
        try:
            url = f"{self.base_url}/_cluster/health"
            response = await self.client.get(url)
            response.raise_for_status()
            return {
                "status": "connected",
                "cluster_health": response.json()
            }
        except Exception as e:
            return {
                "status": "error", 
                "message": str(e)
            }
    
    async def search(self, index: str, query: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecutar búsqueda en Elasticsearch"""
        url = f"{self.base_url}/{index}/_search"
        
        try:
            response = await self.client.post(url, json=query)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error en búsqueda Elasticsearch: {e}")
            raise
    
    async def get_services(self) -> List[Dict[str, Any]]:
        """Obtener lista de servicios monitoreados"""
        query = {
            "size": 0,
            "aggs": {
                "services": {
                    "terms": {
                        "field": "service.name",
                        "size": 100
                    },
                    "aggs": {
                        "environments": {
                            "terms": {
                                "field": "service.environment",
                                "size": 10
                            }
                        },
                        "versions": {
                            "terms": {
                                "field": "service.version",
                                "size": 5
                            }
                        },
                        "last_seen": {
                            "max": {
                                "field": "@timestamp"
                            }
                        }
                    }
                }
            },
            "query": {
                "range": {
                    "@timestamp": {
                        "gte": "now-24h"
                    }
                }
            }
        }
        
        result = await self.search("apm-*-metric-*", query)
        services = []
        
        for bucket in result.get("aggregations", {}).get("services", {}).get("buckets", []):
            service = {
                "name": bucket["key"],
                "doc_count": bucket["doc_count"],
                "environments": [env["key"] for env in bucket["environments"]["buckets"]],
                "versions": [ver["key"] for ver in bucket["versions"]["buckets"]],
                "last_seen": bucket["last_seen"]["value_as_string"] if bucket["last_seen"]["value"] else None
            }
            services.append(service)
        
        return services
    
    async def get_service_metrics(self, service_name: str, time_range: str = "1h") -> Dict[str, Any]:
        """Obtener métricas de un servicio específico"""
        query = {
            "size": 0,
            "query": {
                "bool": {
                    "must": [
                        {"term": {"service.name": service_name}},
                        {"range": {"@timestamp": {"gte": f"now-{time_range}"}}}
                    ]
                }
            },
            "aggs": {
                "avg_response_time": {
                    "avg": {"field": "transaction.duration.us"}
                },
                "percentiles_response_time": {
                    "percentiles": {
                        "field": "transaction.duration.us",
                        "percents": [50, 95, 99]
                    }
                },
                "total_requests": {
                    "value_count": {"field": "@timestamp"}
                },
                "error_count": {
                    "filter": {"term": {"transaction.result": "error"}}
                },
                "throughput_over_time": {
                    "date_histogram": {
                        "field": "@timestamp",
                        "fixed_interval": "5m",
                        "min_doc_count": 0
                    }
                },
                "memory_usage": {
                    "avg": {"field": "system.memory.actual.used.pct"}
                },
                "cpu_usage": {
                    "avg": {"field": "system.cpu.total.norm.pct"}
                },
                "top_transactions": {
                    "terms": {
                        "field": "transaction.name",
                        "size": 10
                    },
                    "aggs": {
                        "avg_duration": {
                            "avg": {"field": "transaction.duration.us"}
                        }
                    }
                }
            }
        }
        
        return await self.search("apm-*-metric-*,apm-*-transaction-*", query)
    
    async def get_recent_errors(self, service_name: str = None, limit: int = 10) -> List[Dict[str, Any]]:
        """Obtener errores recientes"""
        query = {
            "size": limit,
            "sort": [{"@timestamp": "desc"}],
            "_source": [
                "@timestamp", "service.name", "service.environment", 
                "error.exception", "error.message", "transaction.name",
                "url.full", "error.grouping_key", "error.id"
            ],
            "query": {
                "bool": {
                    "must": [
                        {"range": {"@timestamp": {"gte": "now-4h"}}}
                    ]
                }
            }
        }
        
        if service_name:
            query["query"]["bool"]["must"].append({"term": {"service.name": service_name}})
        
        result = await self.search("apm-*-error-*", query)
        errors = []
        
        for hit in result.get("hits", {}).get("hits", []):
            source = hit["_source"]
            exception = source.get("error", {}).get("exception", [{}])[0] if source.get("error", {}).get("exception") else {}
            
            error = {
                "timestamp": source.get("@timestamp"),
                "service": source.get("service", {}).get("name"),
                "environment": source.get("service", {}).get("environment"),
                "message": exception.get("message", "") or source.get("error", {}).get("message", ""),
                "type": exception.get("type", ""),
                "transaction": source.get("transaction", {}).get("name"),
                "url": source.get("url", {}).get("full", ""),
                "grouping_key": source.get("error", {}).get("grouping_key"),
                "error_id": source.get("error", {}).get("id")
            }
            errors.append(error)
        
        return errors
    
    async def get_slow_transactions(self, service_name: str = None, threshold_ms: int = 1000, limit: int = 20) -> List[Dict[str, Any]]:
        """Obtener transacciones lentas"""
        query = {
            "size": limit,
            "sort": [{"transaction.duration.us": "desc"}],
            "_source": [
                "@timestamp", "service.name", "transaction.name", "transaction.type",
                "transaction.duration.us", "transaction.result", "url.full",
                "user_agent.original", "client.ip"
            ],
            "query": {
                "bool": {
                    "must": [
                        {"range": {"@timestamp": {"gte": "now-2h"}}},
                        {"range": {"transaction.duration.us": {"gte": threshold_ms * 1000}}}
                    ]
                }
            }
        }
        
        if service_name:
            query["query"]["bool"]["must"].append({"term": {"service.name": service_name}})
        
        result = await self.search("apm-*-transaction-*", query)
        transactions = []
        
        for hit in result.get("hits", {}).get("hits", []):
            source = hit["_source"]
            transaction = {
                "timestamp": source.get("@timestamp"),
                "service": source.get("service", {}).get("name"),
                "name": source.get("transaction", {}).get("name"),
                "type": source.get("transaction", {}).get("type"),
                "duration_ms": round(source.get("transaction", {}).get("duration", {}).get("us", 0) / 1000, 2),
                "result": source.get("transaction", {}).get("result"),
                "url": source.get("url", {}).get("full", ""),
                "user_agent": source.get("user_agent", {}).get("original", ""),
                "client_ip": source.get("client", {}).get("ip", "")
            }
            transactions.append(transaction)
        
        return transactions
    
    async def get_error_trends(self, service_name: str = None, time_range: str = "24h") -> Dict[str, Any]:
        """Obtener tendencias de errores"""
        query = {
            "size": 0,
            "query": {
                "bool": {
                    "must": [
                        {"range": {"@timestamp": {"gte": f"now-{time_range}"}}}
                    ]
                }
            },
            "aggs": {
                "errors_over_time": {
                    "date_histogram": {
                        "field": "@timestamp",
                        "fixed_interval": "1h",
                        "min_doc_count": 0
                    }
                },
                "error_types": {
                    "terms": {
                        "field": "error.exception.type",
                        "size": 10
                    }
                },
                "affected_services": {
                    "terms": {
                        "field": "service.name",
                        "size": 10
                    }
                }
            }
        }
        
        if service_name:
            query["query"]["bool"]["must"].append({"term": {"service.name": service_name}})
        
        return await self.search("apm-*-error-*", query)

# Crear cliente Elastic APM
elastic_client = ElasticAPMClient(
    ELASTIC_BASE_URL, 
    ELASTIC_API_KEY, 
    ELASTIC_VERIFY_SSL, 
    ELASTIC_TIMEOUT
)

# Crear aplicación FastMCP
mcp = FastMCP("Elastic APM Monitor")

# ===== RECURSOS =====

@mcp.resource("elastic://services")
async def get_services_resource() -> str:
    """Lista de servicios monitoreados en APM"""
    services = await elastic_client.get_services()
    return json.dumps(services, indent=2)

@mcp.resource("elastic://errors")
async def get_errors_resource() -> str:
    """Errores recientes en todas las aplicaciones"""
    errors = await elastic_client.get_recent_errors()
    return json.dumps(errors, indent=2)

@mcp.resource("elastic://slow-transactions")
async def get_slow_transactions_resource() -> str:
    """Transacciones con alto tiempo de respuesta"""
    slow_txns = await elastic_client.get_slow_transactions()
    return json.dumps(slow_txns, indent=2)

@mcp.resource("elastic://health")
async def get_health_resource() -> str:
    """Estado de salud del cluster Elastic"""
    health = await elastic_client.test_connection()
    return json.dumps(health, indent=2)

# ===== HERRAMIENTAS =====

@mcp.tool()
async def get_service_health(service_name: str, time_range: str = "1h") -> str:
    """
    Obtener estado de salud de un servicio específico
    
    Args:
        service_name: Nombre del servicio a consultar
        time_range: Rango de tiempo (ej: 1h, 24h, 7d)
    """
    try:
        metrics = await elastic_client.get_service_metrics(service_name, time_range)
        
        # Procesar métricas
        aggs = metrics.get("aggregations", {})
        avg_response_time = aggs.get("avg_response_time", {}).get("value", 0)
        percentiles = aggs.get("percentiles_response_time", {}).get("values", {})
        total_requests = aggs.get("total_requests", {}).get("value", 0)
        error_count = aggs.get("error_count", {}).get("doc_count", 0)
        memory_pct = aggs.get("memory_usage", {}).get("value", 0)
        cpu_pct = aggs.get("cpu_usage", {}).get("value", 0)
        
        error_rate = (error_count / total_requests * 100) if total_requests > 0 else 0
        
        # Determinar estado de salud
        health_status = "healthy"
        if error_rate > 5:
            health_status = "critical"
        elif error_rate > 1 or (avg_response_time and avg_response_time > 2000000):  # 2s
            health_status = "warning"
        
        health_report = {
            "service": service_name,
            "time_range": time_range,
            "health_status": health_status,
            "metrics": {
                "avg_response_time_ms": round(avg_response_time / 1000, 2) if avg_response_time else 0,
                "p50_response_time_ms": round(percentiles.get("50.0", 0) / 1000, 2),
                "p95_response_time_ms": round(percentiles.get("95.0", 0) / 1000, 2),
                "p99_response_time_ms": round(percentiles.get("99.0", 0) / 1000, 2),
                "error_rate_pct": round(error_rate, 2),
                "total_requests": total_requests,
                "error_count": error_count,
                "memory_usage_pct": round(memory_pct * 100, 2) if memory_pct else 0,
                "cpu_usage_pct": round(cpu_pct * 100, 2) if cpu_pct else 0
            },
            "top_transactions": []
        }
        
        # Agregar top transacciones
        for bucket in aggs.get("top_transactions", {}).get("buckets", []):
            health_report["metrics"]["top_transactions"].append({
                "name": bucket["key"],
                "avg_duration_ms": round(bucket["avg_duration"]["value"] / 1000, 2),
                "request_count": bucket["doc_count"]
            })
        
        return json.dumps(health_report, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"Error obteniendo métricas: {str(e)}"}, indent=2)

@mcp.tool()
async def get_error_summary(service_name: str = None, time_range: str = "4h") -> str:
    """
    Obtener resumen de errores por servicio
    
    Args:
        service_name: Nombre del servicio (opcional)
        time_range: Rango de tiempo para analizar errores
    """
    try:
        # Obtener errores recientes
        errors = await elastic_client.get_recent_errors(service_name, 50)
        
        # Obtener tendencias
        trends = await elastic_client.get_error_trends(service_name, time_range)
        
        summary = {
            "total_errors": len(errors),
            "service_filter": service_name,
            "time_range": time_range,
            "recent_errors": errors[:5],  # Solo los 5 más recientes
            "error_breakdown": {
                "by_type": {},
                "by_service": {},
                "by_transaction": {}
            },
            "trends": {
                "hourly_counts": [],
                "top_error_types": [],
                "affected_services": []
            }
        }
        
        # Agrupar errores por diferentes dimensiones
        for error in errors:
            error_type = error.get("type", "Unknown")
            service = error.get("service", "Unknown")
            transaction = error.get("transaction", "Unknown")
            
            # Por tipo
            summary["error_breakdown"]["by_type"][error_type] = \
                summary["error_breakdown"]["by_type"].get(error_type, 0) + 1
            
            # Por servicio
            summary["error_breakdown"]["by_service"][service] = \
                summary["error_breakdown"]["by_service"].get(service, 0) + 1
            
            # Por transacción
            summary["error_breakdown"]["by_transaction"][transaction] = \
                summary["error_breakdown"]["by_transaction"].get(transaction, 0) + 1
        
        # Procesar tendencias
        trend_aggs = trends.get("aggregations", {})
        
        # Conteos por hora
        for bucket in trend_aggs.get("errors_over_time", {}).get("buckets", []):
            summary["trends"]["hourly_counts"].append({
                "timestamp": bucket["key_as_string"],
                "count": bucket["doc_count"]
            })
        
        # Top tipos de error
        for bucket in trend_aggs.get("error_types", {}).get("buckets", []):
            summary["trends"]["top_error_types"].append({
                "type": bucket["key"],
                "count": bucket["doc_count"]
            })
        
        # Servicios afectados
        for bucket in trend_aggs.get("affected_services", {}).get("buckets", []):
            summary["trends"]["affected_services"].append({
                "service": bucket["key"],
                "error_count": bucket["doc_count"]
            })
        
        return json.dumps(summary, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"Error obteniendo errores: {str(e)}"}, indent=2)

@mcp.tool() 
async def analyze_performance(service_name: str = None, threshold_ms: int = 1000) -> str:
    """
    Analizar rendimiento de servicios
    
    Args:
        service_name: Nombre del servicio (opcional)
        threshold_ms: Umbral en ms para transacciones lentas
    """
    try:
        slow_txns = await elastic_client.get_slow_transactions(service_name, threshold_ms, 30)
        
        analysis = {
            "threshold_ms": threshold_ms,
            "service_filter": service_name,
            "slow_transactions_count": len(slow_txns),
            "slowest_transactions": slow_txns[:10],  # Top 10 más lentas
            "performance_summary": {},
            "patterns": {
                "by_transaction_type": {},
                "by_service": {},
                "by_hour": {},
                "common_issues": []
            }
        }
        
        if slow_txns:
            durations = [txn["duration_ms"] for txn in slow_txns]
            analysis["performance_summary"] = {
                "avg_duration_ms": round(sum(durations) / len(durations), 2),
                "max_duration_ms": round(max(durations), 2),
                "min_duration_ms": round(min(durations), 2),
                "median_duration_ms": round(sorted(durations)[len(durations)//2], 2)
            }
            
            # Analizar patrones
            for txn in slow_txns:
                # Por tipo de transacción
                txn_type = txn.get("type", "Unknown")
                if txn_type not in analysis["patterns"]["by_transaction_type"]:
                    analysis["patterns"]["by_transaction_type"][txn_type] = {"count": 0, "avg_duration": 0}
                analysis["patterns"]["by_transaction_type"][txn_type]["count"] += 1
                
                # Por servicio
                service = txn.get("service", "Unknown")
                if service not in analysis["patterns"]["by_service"]:
                    analysis["patterns"]["by_service"][service] = {"count": 0, "avg_duration": 0}
                analysis["patterns"]["by_service"][service]["count"] += 1
                
                # Por hora
                if txn.get("timestamp"):
                    hour = datetime.fromisoformat(txn["timestamp"].replace("Z", "+00:00")).hour
                    analysis["patterns"]["by_hour"][str(hour)] = \
                        analysis["patterns"]["by_hour"].get(str(hour), 0) + 1
            
            # Identificar problemas comunes
            if analysis["performance_summary"]["avg_duration_ms"] > threshold_ms * 2:
                analysis["patterns"]["common_issues"].append("Consistent slow performance across transactions")
            
            if len(set(txn.get("service") for txn in slow_txns)) == 1:
                analysis["patterns"]["common_issues"].append("Performance issues concentrated in single service")
            
            # URLs más problemáticas
            url_counts = {}
            for txn in slow_txns:
                url = txn.get("url", "")
                if url:
                    url_counts[url] = url_counts.get(url, 0) + 1
            
            if url_counts:
                most_problematic_url = max(url_counts.items(), key=lambda x: x[1])
                if most_problematic_url[1] > 1:
                    analysis["patterns"]["common_issues"].append(
                        f"URL with repeated issues: {most_problematic_url[0]} ({most_problematic_url[1]} occurrences)"
                    )
        
        return json.dumps(analysis, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"Error analizando rendimiento: {str(e)}"}, indent=2)

@mcp.tool()
async def test_elastic_connection() -> str:
    """Probar conectividad con el cluster de Elastic APM"""
    result = await elastic_client.test_connection()
    return json.dumps(result, indent=2)

# Ejecutar servidor
if __name__ == "__main__":
    mcp.run()