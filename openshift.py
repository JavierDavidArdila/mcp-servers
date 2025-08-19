from typing import Any
from mcp.server.fastmcp import FastMCP
import os
import logging
from dotenv import load_dotenv

# Cargar variables de entorno desde archivo .env
load_dotenv()

# Logger para registrar eventos y errores
log_level = os.getenv("LOG_LEVEL", "INFO").upper()
handlers = [
    logging.StreamHandler(),
    logging.FileHandler("mcp_server.log")
]
logging.basicConfig(
    level=getattr(logging, log_level),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=handlers
)


# Initializa servidor FastMCP de OpenShift Container Platform.
# Esta es una versión completa que incluye todas las dependencias y configuraciones necesarias.
mcp = FastMCP("Openshift Container Platform", "ocp v2.0")

CLUSER_LIST = {
    "op": "OpenShift On-Premises",
    "arodevqa": "Azure Red Hat OpenShift Desarrollo/Calidad",
    "arodevqanlz": "Azure Red Hat OpenShift Desarrollo/Calidad NLZ",
    "aroprod": "Azure Red Hat OpenShift Production",
    "aroprodnlz": "Azure Red Hat OpenShift Production NLZ"
}

CLUSER_INFO = {
    "op": {
        "url": "https://api.ocpprd.claro.co:6443",
        "token": os.getenv("OP_TOKEN")
    },
    "arodevqa": {
        "url": "https://api.r05oof71.eastus2.aroapp.io:6443",
        "token": os.getenv("ARO_DEVQA_TOKEN")
    },
    "arodevqanlz": {
        "url": "https://api.dev-claro-co.eastus2.aroapp.io:6443",
        "token": os.getenv("ARO_DEVQA_NLZ_TOKEN")
    },
    "aroprod": {
        "url": "https://api.t7bm85w2.eastus2.aroapp.io:6443",
        "token": os.getenv("ARO_PROD_TOKEN")
    },
    "aroprodnlz": {
        "url": "https://api.prd-claro-co.eastus2.aroapp.io:6443",
        "token": os.getenv("ARO_PROD_NLZ_TOKEN")
    }
}

## Gestión de cluster
# Listar los clusters de OpenShift disponibles
@mcp.tool()
async def ocp_list_clusters() -> Any:
    """
    List available OpenShift clusters.\n
    *Lista los clusters de OpenShift disponibles.*

    Returns:
        list: A list of available OpenShift clusters.\n\tUna lista de los clusters de OpenShift disponibles.
    """
    logging.info("Listing available OpenShift clusters.")
    return CLUSER_LIST

# Cambiar de cluster de OpenShift
@mcp.tool()
async def ocp_change_cluster(cluster_name: str) -> Any:
    """
    Change the current OpenShift cluster context.\n
    *Cambia el contexto del cluster de OpenShift actual.*

    Args:
        cluster_name (str): The name of the cluster to switch to.\n\tEl nombre del cluster al que cambiar.

    Returns:
        str: A string indicating the success or failure of the operation.\n\tUna cadena que indica el éxito o fracaso de la operación.
    Raises:
        subprocess.CalledProcessError: If the command fails to execute.\n\tLanza un error si el comando falla al ejecutarse.
    """
    logging
    import subprocess
    logging.info(f"Switching to OpenShift cluster '{cluster_name}'.")
    if cluster_name not in CLUSER_INFO:
        logging.error(f"Cluster '{cluster_name}' not found in available clusters.")
        return {"error": f"Cluster '{cluster_name}' not found."}
    if not CLUSER_INFO[cluster_name]["token"]:
        logging.error(f"Token for cluster '{cluster_name}' is not set.")
        return {"error": f"Token for cluster '{cluster_name}' is not set."}
    command = ["oc", "login", CLUSER_INFO[cluster_name]["url"], "--token", CLUSER_INFO[cluster_name]["token"], "--insecure-skip-tls-verify=true"]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )
        logging.info(f"Switched to cluster '{cluster_name}' successfully.")
        logging.debug(f"Command output: {result.stdout.strip()}")
        # Actualizar el contexto actual del cluster
        return f"Switched to cluster '{cluster_name}' successfully."
    except subprocess.CalledProcessError as e:
        logging.error(f"Failed to switch to cluster '{cluster_name}': {str(e)}")    
        return {"error": str(e)}


## Ver versión de linea de comandos de OpenShift
@mcp.tool()
async def ocp_version() -> Any:
    """
    Get the version of the OpenShift CLI.\n
    *Obtiene la versión de la línea de comandos de OpenShift.*

    Returns:
        str: The version of the OpenShift CLI.\n\tLa versión de la línea de comandos de OpenShift.
    """
    logging.info("Retrieving OpenShift CLI version.")
    import subprocess
    command = ["oc", "version", "--client"]
    
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        return {"error": str(e)}

# Crear namespace desde plantilla.
@mcp.tool()
async def create_namespace_from_template(name: str, display_name: str, description: str, cpu_limit: str, memory_limit: str) -> Any:
    """
    Crea un namespace en OpenShift a partir de una plantilla con los parámetros especificados.

    Args:
        name (str): Nombre del namespace.
        display_name (str): Nombre para mostrar del namespace.
        description (str): Descripción del namespace.
        cpu_limit (str): Límite de CPU para el namespace.
        memory_limit (str): Límite de memoria para el namespace.
    Returns:
        str: Mensaje de éxito o error al crear el namespace.
    Raises:
        subprocess.CalledProcessError: Lanza un error si el comando falla al ejecutarse.
    """
    logging.info(f"Creating namespace '{name}' with display name '{display_name}' and description '{description}'.")
    import subprocess
    import tempfile
    
    # Crear un archivo temporal con la plantilla YAML
    import subprocess
    command = [
                "oc", 
                "process", 
                "namespaces", 
                "-n", 
                "operaciones-ocp", 
                "-p", 
                f"NAMESPACE_NAME={name} DISPLAY_NAME={display_name} DESCRIPTION={description} CPU_LIMIT={cpu_limit} MEMORY_LIMIT={memory_limit}", 
                "|", 
                "oc", 
                "apply", 
                "-f", 
                "-"
                ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )
        return {"cluster_components": result.stdout}
    except subprocess.CalledProcessError as e:
        return {"error": str(e)}

## Ejecutar comandos de OpenShift, no requiere enviar parametro "oc" en el comando.
@mcp.tool()
async def ocp_exec_command(command: str) -> Any:
    """
    Execute a command in the OpenShift CLI.\n
    *Ejecuta un comando en la línea de comandos de OpenShift, no requiere enviar parametro "oc" en el comando. EJEMPLO: "oc get nodes" => "get nodes.*

    Args:
        command (str): The command to execute in the OpenShift CLI.\n\tEl comando a ejecutar en la línea de comandos de OpenShift.

    Returns:
        str: The output of the executed command.\n\tLa salida del comando ejecutado.
    Raises:
        subprocess.CalledProcessError: If the command fails to execute.\n\tLanza un error si el comando falla al ejecutarse.
    """
    logging.info(f"Executing OpenShift command: {command}")
    import subprocess
    command_list = ["oc"] + command.split()
    
    try:
        result = subprocess.run(
            command_list,
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        return {"error": str(e)}


if __name__ == "__main__":
    # Inicialización y ejecución del servidor
    mcp.run(transport='stdio')