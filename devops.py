from typing import Any
from mcp.server.fastmcp import FastMCP
import os
from dotenv import load_dotenv

# Cargar variables de entorno desde archivo .env
load_dotenv()

# Constantes de configuración
URL_AZURE_DEVOPS = "https://dev.azure.com"
API_VERSION = "7.1"
API_TOKEN = os.getenv("DEVOPS-TOKEN", "your_personal_access_token_here")  # Reemplaza con tu token de acceso personal
organization = os.getenv("AZURE_DEVOPS_ORGANIZATION", "OrgClaroColombia")

# Initializa servidor FastMCP de Azure DEVOPS.
mcp = FastMCP("Azure DEVOPS Claro", "devops v1.0")

## Listr los proyectos de Azure DevOps disponibles.
@mcp.tool()
async def devops_list_projects() -> Any:
    """
    List available Azure DevOps projects.\n
    *Lista los proyectos de Azure DevOps disponibles.*

    Returns:
        list: A list of available Azure DevOps projects.\n\tUna lista de los proyectos de Azure DevOps disponibles.
    """
    return await async_call_azure_devops_api(f"/_apis/projects", params={"$top": 500})

## Llamdos asincrónicos para Azure DevOps
async def async_call_azure_devops_api(endpoint: str, params: dict = None, format: str = "json") -> Any:
    """
    Realiza una llamada asincrónica a la API de Azure DevOps.

    Args:
        endpoint (str): El endpoint de la API de Azure DevOps.
        params (dict, optional): Parámetros adicionales para la solicitud.

    Returns:
        Any: Respuesta de la API de Azure DevOps.
    """
    import httpx

    url = f"{URL_AZURE_DEVOPS}/{organization}/{endpoint}"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_TOKEN}"
    }
    if params is None:
        params = {}
    params["api-version"] = API_VERSION
    async with httpx.AsyncClient() as client:
        response = await client.get(url, headers=headers, params=params)
        if format == "json":
            return response.json()
        else:
            print(response)

            return response.text

# Obtener archivos de un repositorio específico en Azure DevOps
@mcp.tool()
async def devops_get_repo_files(project: str, repo: str, scope: str = "/") -> Any:
    """
    Get files from a specific Azure DevOps repository.\n
    *Obtener archivos de un repositorio específico en Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.
        scope (str): The scope or path to retrieve files from.

    Returns:
        list: A list of files in the specified Azure DevOps repository.\n\tUna lista de archivos en el repositorio de Azure DevOps especificado.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/items", params={"$top": 100, "scope": scope})

#Consulta el repositorio proporcionado para obtener sus referencias y las devuelve.
@mcp.tool()
async def devops_get_repo_refs(project: str, repo: str) -> Any:
    """
    Get references from a specific Azure DevOps repository.\n
    *Obtener referencias de un repositorio específico de Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.

    Returns:
        dict: A dictionary containing references from the specified Azure DevOps repository.\n\tUn diccionario que contiene referencias del repositorio de Azure DevOps especificado.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/refs")

# Obtener el commit más reciente de un repositorio y rama específicos en Azure DevOps
@mcp.tool()
async def devops_get_latest_commit(project: str, repo: str, branch: str = "main") -> Any:
    """
    Get the latest commit from a specific Azure DevOps repository and branch.\n
    *Obtener el último commit de un repositorio y rama específicos de Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.
        branch (str): The branch to retrieve the latest commit from.

    Returns:
        dict: The latest commit information from the specified Azure DevOps repository and branch.\n\tLa información del último commit del repositorio y rama especificados de Azure DevOps.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/commits", params={"$top": 1})

# Obtener información de commit de un repositorio específico en Azure DevOps
@mcp.tool()
async def devops_get_commit_info(project: str, repo: str, commit_id: str) -> Any:
    """
    Get commit information from a specific Azure DevOps repository.\n
    *Obtener información de commit de un repositorio específico de Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.
        commit_id (str): The ID of the commit to retrieve information for.

    Returns:
        dict: The commit information from the specified Azure DevOps repository.\n\tLa información del commit del repositorio de Azure DevOps especificado.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/commits/{commit_id}")

# devuelve la colección de objetos debajo del árbol especificado. Los árboles son carpetas en un repositorio de Git.
@mcp.tool()
async def devops_get_repo_tree(project: str, repo: str, scope: str = "/", sha1: str = "HEAD", recursive: bool = False) -> Any:
    """
    Get the tree of files in a specific Azure DevOps repository.\n

    *Obtener el árbol de archivos en un repositorio específico de Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.
        scope (str): The scope or path to retrieve the tree from.

    Returns:
        dict: A dictionary representing the tree structure of files in the specified Azure DevOps repository.\n\tUn diccionario que representa la estructura del árbol de archivos en el repositorio de Azure DevOps especificado.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/trees/{sha1}", params={"scopePath": scope, "$top": 100, "recursive": recursive})

# Obtener el contenido de un archivo específico en un repositorio de Azure DevOps
@mcp.tool()
async def devops_get_file_content(project: str, repo: str, file_path: str, sha1: str = "HEAD") -> Any:
    """
    Get the content of a specific file in an Azure DevOps repository.\n
    *Obtener el contenido de un archivo específico en un repositorio de Azure DevOps.*

    Args:
        project (str): The name of the Azure DevOps project.
        repo (str): The name of the Azure DevOps repository.
        file_path (str): The path to the file within the repository.
        sha1 (str): The commit SHA or branch to retrieve the file content from.

    Returns:
        str: The content of the specified file in the Azure DevOps repository.\n\tEl contenido del archivo especificado en el repositorio de Azure DevOps.
    """
    return await async_call_azure_devops_api(f"{project}/_apis/git/repositories/{repo}/items", params={"scopePath": file_path, "versionDescriptor.version": sha1, "versionDescriptor.versionType": "commit"}, format="text")

# Listar repositorios de Azure DevOps desde un proyecto específico
@mcp.tool()
async def devops_list_repos(project: str) -> Any:
    """
    List available Azure DevOps repositories.\n
    *Lista los repositorios de Azure DevOps disponibles.*

    Returns:
        list: A list of available Azure DevOps repositories.\n\tUna lista de los repositorios de Azure DevOps disponibles.
    """
    repos = await async_call_azure_devops_api(f"{project}/_apis/git/repositories", params={"$top": 500})
    return [{"name": repo['name'], "id": repo["id"], "defaultBranch": repo.get("defaultBranch", "")} for repo in repos.get('value', [])]


if __name__ == "__main__":
    # Inicialización y ejecución del servidor
    mcp.run(transport='stdio')


#import asyncio
#projects = asyncio.run(devops_list_projects())
#print(projects)

#reposoitories =  asyncio.run(devops_list_repos("API MANAGEMENT"))
#print(reposoitories)

#refs = asyncio.run(devops_get_repo_refs("API MANAGEMENT", "MSSofResoMngShortLink"))
#print(refs)
#commits = asyncio.run(devops_get_latest_commit("API MANAGEMENT", "MSSofResoMngShortLink", "refs/heads/master"))
#print(commits)
#commit_id = commits['value'][0]['commitId']
#commit_info = asyncio.run(devops_get_commit_info("API MANAGEMENT", "MSSofResoMngShortLink", commit_id))
#print(commit_info)
#tree = asyncio.run(devops_get_repo_tree("API MANAGEMENT", "MSSofResoMngShortLink", scope="/", sha1="87379fb78ecf40d8429ab32d74e5f8da493e6374", recursive=True))
#print(tree)
#file = asyncio.run(devops_get_file_content("b3f323a1-6f01-4ed2-aebe-21e85f8e3a94", "MSSofResoMngShortLink", "src/APIMSofResoMngShortLink/createURLShortener.ts", sha1="7c2046e065b38174ad2697ed33c581f336ada15d"))
#print(file)  """
