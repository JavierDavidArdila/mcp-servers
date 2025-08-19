import asyncio
import os
import subprocess
from mcp.server.fastmcp import FastMCP
import logging

# Configurar logging para debug
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initializa servidor FastMCP de Linux.
mcp = FastMCP("Linux", "Ambiente de Linux v1.0")

# Configuración de hosts disponibles - Se puede extender dinámicamente
hosts = {
    "bastion_ocp": {
        "ip": "100.123.59.7",
        "port": 22,
        "user": "root",
    },
    "agendamiento_04" : {
        "ip": "192.168.18.69",
        "port": 22,
        "user": "SOPORTE",
        "path_logs": "/usr/local/apache2/logs/"
    },
    "LNXCEAPPR01": {
        "ip": "172.24.208.11",
        "port": 22,
        "user": "eqw4098a"
    },
    "LNXCEAPPR02": {
        "ip": "172.24.208.12",
        "port": 22,
        "user": "eqw4098a"
    }
    
}

# Crear clave SSH para el host (SSH-keygen), la almacena para poder realizar la conexión y retornar su contenido
@mcp.tool()
def create_ssh_key(host: str):
    '''
        Crea una clave SSH para el host especificado, la almacena y retorna su contenido.
    '''
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    path = os.path.expanduser(f"~/.ssh/id_rsa_{host}")
    # Generar claves SSH
    command = ["ssh-keygen", "-t", "rsa", "-b", "2048", "-f", path, "-N", "", "-C", f"{host}@mcp"]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        print(f"Clave SSH generada en: {path}")
        # Leer el contenido de la clave pública
        with open(f"{path}.pub", 'r') as f:
            key = f.read().strip()
        print(f"Clave pública:\n{key}")
        # Retornar la clave pública
        return f"Clave SSH generada y almacenada en {path}. Contenido de la clave pública:\n{key}"    
    except subprocess.CalledProcessError as e:
        print(f"Error al generar la clave SSH: {e.stderr}")

# Agregar un nuevo host al servidor
@mcp.tool()
def add_host(name: str, ip: str, port: int = 22, user: str = "root"):
    '''
        Agrega un nuevo host a la lista de hosts disponibles.
    '''
    hosts[name] = {
        "ip": ip,
        "port": port,
        "user": user
    }
    return f"Host '{name}' agregado exitosamente: {user}@{ip}:{port}"

# Retorna la lista de hosts disponibles.
@mcp.tool()
def list_hosts():
    '''
        Lista todos los hosts configurados disponibles para conexión SSH.
    '''
    return hosts

# Listar el contenido de un directorio en el host remoto.
@mcp.tool()
def list_directory(host: str):
    '''
        Lista el contenido de un directorio en el host remoto especificado.
    '''
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    
    command = f"ls -la '{hosts[host]['path_logs']}'" if "path_logs" in hosts[host] else "ls -la"
    
    try:
        result = run_command(host, command)
        return result
    except Exception as e:
        return {"error": str(e)}

# Descarga de archivos desde un host remoto en temporario.
@mcp.tool()
def download_file(host: str, remote_path: str):
    '''
        Descarga un archivo desde un host remoto a un archivo temporal local.
    '''
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    
    import tempfile
    
    # Crear un archivo temporal
    temp_file = tempfile.NamedTemporaryFile(delete=False)
    temp_file.close()
    
    command = [
        "scp",
        "-P", str(hosts[host]["port"]),
        f"{hosts[host]['user']}@{hosts[host]['ip']}:{remote_path}",
        temp_file.name
    ]
    
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        # Retornar el contenido del archivo descargado
        with open(temp_file.name, 'r') as f:
            content = f.read()
        return {"content": content}
    except subprocess.CalledProcessError as e:
        return {"error": str(e)}

# Ejecuta commandos remotos en el host especificado.
#@mcp.tool()
def run_command(host: str, command: str):
    '''
        Ejecuta un comando en el host remoto especificado.
    '''
    # Verificar que el host existe en la lista
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    
    # Acceder correctamente a los datos del host
    host_info = hosts[host]
    
    # Opciones SSH adicionales con mejor diagnóstico
    ssh_options = [
        "-o", "ConnectTimeout=10",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=VERBOSE",  # Cambiado para más detalles
        "-o", "PasswordAuthentication=no",
        "-o", "PubkeyAuthentication=yes",
        "-o", "BatchMode=yes",
        "-p", str(host_info["port"])
    ]
    
    # Construir el comando SSH con opciones adicionales
    ssh_command = [
        "ssh"
    ] + ssh_options + [
        f'{host_info["user"]}@{host_info["ip"]}', 
        command
    ]
    
    # Log del comando para debug
    logger.debug(f"Ejecutando comando SSH: {' '.join(ssh_command)}")
    
    try:
        # Obtener variables de entorno actuales para SSH
        env = os.environ.copy()
        
        result = subprocess.run(
            ssh_command,
            capture_output=True,
            text=True,
            check=False,  # No lanzar excepción en error
            timeout=30,
            env=env
        )
        
        # Análisis detallado del resultado
        if result.returncode == 0:
            return result.stdout.strip() if result.stdout else "Comando ejecutado exitosamente (sin salida)"
        else:
            # Análisis de códigos de error SSH específicos
            error_details = f"Error SSH (código {result.returncode})"
            
            if result.returncode == 255:
                error_details += " - Error de conexión/autenticación SSH"
            elif result.returncode == 1:
                error_details += " - Error en el comando remoto"
            elif result.returncode == 2:
                error_details += " - Uso incorrecto del comando"
            
            if result.stderr:
                error_details += f"\nSTDERR: {result.stderr.strip()}"
            if result.stdout:
                error_details += f"\nSTDOUT: {result.stdout.strip()}"
                
            # Sugerencias de diagnóstico
            if result.returncode == 255:
                error_details += "\n\nPosibles causas:"
                error_details += "\n- Clave SSH no configurada o incorrecta"
                error_details += "\n- Host no accesible en la red"
                error_details += "\n- Usuario no válido"
                error_details += "\n- Puerto SSH bloqueado"
                
            logger.error(error_details)
            return error_details
        
    except subprocess.TimeoutExpired:
        error_msg = "Error: El comando excedió el tiempo límite de 30 segundos"
        logger.error(error_msg)
        return error_msg
        
    except Exception as e:
        error_msg = f"Error inesperado: {str(e)}"
        logger.error(error_msg)
        return error_msg

# Función adicional para testing de conectividad
@mcp.tool()
def test_connectivity(host: str):
    '''
        Prueba la conectividad SSH básica con el host especificado.
    '''
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    
    host_info = hosts[host]
    
    # Comando simple de ping SSH con más opciones de diagnóstico
    ssh_command = [
        "ssh",
        "-o", "ConnectTimeout=5",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=VERBOSE",
        "-o", "PasswordAuthentication=no",
        "-o", "PubkeyAuthentication=yes",
        "-p", str(host_info["port"]),
        f'{host_info["user"]}@{host_info["ip"]}',
        "echo 'SSH connection successful'"
    ]
    
    try:
        result = subprocess.run(
            ssh_command,
            capture_output=True,
            text=True,
            timeout=10,
            env=os.environ.copy()
        )
        
        if result.returncode == 0:
            return f"✓ Conectividad SSH exitosa con {host}"
        else:
            error_details = f"✗ Error de conectividad SSH con {host} (código {result.returncode})"
            if result.stderr:
                error_details += f"\nSTDERR: {result.stderr.strip()}"
            if result.stdout:
                error_details += f"\nSTDOUT: {result.stdout.strip()}"
            return error_details
            
    except Exception as e:
        return f"✗ Error probando conectividad con {host}: {str(e)}"

# Nueva función para diagnóstico de SSH
@mcp.tool()
def diagnose_ssh(host: str):
    '''
        Realiza un diagnóstico completo de la conectividad SSH.
    '''
    if host not in hosts:
        return f"Error: Host '{host}' no encontrado. Hosts disponibles: {list(hosts.keys())}"
    
    host_info = hosts[host]
    diagnostics = []
    
    # 1. Test básico de conectividad de red
    ping_cmd = ["ping", "-c", "1", "-W", "3", host_info["ip"]]
    try:
        ping_result = subprocess.run(ping_cmd, capture_output=True, text=True, timeout=5)
        if ping_result.returncode == 0:
            diagnostics.append("✓ Host responde a ping")
        else:
            diagnostics.append("✗ Host no responde a ping")
    except:
        diagnostics.append("✗ No se puede hacer ping al host")
    
    # 2. Test de puerto SSH
    try:
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5)
        result = sock.connect_ex((host_info["ip"], host_info["port"]))
        sock.close()
        if result == 0:
            diagnostics.append(f"✓ Puerto {host_info['port']} está abierto")
        else:
            diagnostics.append(f"✗ Puerto {host_info['port']} no está accesible")
    except Exception as e:
        diagnostics.append(f"✗ Error verificando puerto: {str(e)}")
    
    # 3. Verificar claves SSH disponibles
    ssh_dir = os.path.expanduser("~/.ssh")
    if os.path.exists(ssh_dir):
        key_files = [f for f in os.listdir(ssh_dir) if f.endswith(('.pub', '_rsa', '_ed25519', '_ecdsa')) and not f.endswith('.pub')]
        if key_files:
            diagnostics.append(f"✓ Claves SSH encontradas: {', '.join(key_files)}")
        else:
            diagnostics.append("✗ No se encontraron claves SSH privadas")
    else:
        diagnostics.append("✗ Directorio ~/.ssh no existe")
    
    # 4. Test de SSH con máximo detalle
    ssh_command = [
        "ssh", "-vvv",  # Máximo nivel de verbose
        "-o", "ConnectTimeout=5",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-p", str(host_info["port"]),
        f'{host_info["user"]}@{host_info["ip"]}',
        "exit"
    ]
    
    try:
        ssh_result = subprocess.run(ssh_command, capture_output=True, text=True, timeout=10)
        if ssh_result.returncode == 0:
            diagnostics.append("✓ Autenticación SSH exitosa")
        else:
            diagnostics.append(f"✗ Error de autenticación SSH (código {ssh_result.returncode})")
            if ssh_result.stderr:
                # Extraer líneas importantes del stderr verbose
                stderr_lines = ssh_result.stderr.split('\n')
                important_lines = [line for line in stderr_lines if any(keyword in line.lower() for keyword in 
                                 ['permission denied', 'authentication', 'publickey', 'password', 'connection', 'refused'])]
                if important_lines:
                    diagnostics.append(f"Detalles: {'; '.join(important_lines[:3])}")
    except Exception as e:
        diagnostics.append(f"✗ Error en test SSH: {str(e)}")
    
    return "\n".join(diagnostics)

# Función para verificar configuración SSH
@mcp.tool()
def check_ssh_config():
    '''
        Verifica la configuración SSH local.
    '''
    config_info = []
    
    # Verificar directorio SSH
    ssh_dir = os.path.expanduser("~/.ssh")
    config_info.append(f"Directorio SSH: {ssh_dir}")
    
    if not os.path.exists(ssh_dir):
        config_info.append("✗ Directorio ~/.ssh no existe")
        config_info.append("Sugerencia: Ejecutar 'ssh-keygen -t rsa' para crear claves")
        return "\n".join(config_info)
    
    config_info.append("✓ Directorio ~/.ssh existe")
    
    # Verificar archivos de claves
    key_types = ['id_rsa', 'id_ed25519', 'id_ecdsa', 'id_dsa']
    found_keys = []
    
    for key_type in key_types:
        private_key = os.path.join(ssh_dir, key_type)
        public_key = os.path.join(ssh_dir, f"{key_type}.pub")
        
        if os.path.exists(private_key):
            found_keys.append(key_type)
            config_info.append(f"✓ Clave privada encontrada: {key_type}")
            
            if os.path.exists(public_key):
                config_info.append(f"✓ Clave pública encontrada: {key_type}.pub")
                
                # Mostrar contenido de la clave pública
                try:
                    with open(public_key, 'r') as f:
                        pub_content = f.read().strip()
                        config_info.append(f"Contenido de {key_type}.pub:")
                        config_info.append(pub_content[:100] + "..." if len(pub_content) > 100 else pub_content)
                except:
                    config_info.append(f"✗ Error leyendo {key_type}.pub")
            else:
                config_info.append(f"✗ Clave pública no encontrada: {key_type}.pub")
    
    if not found_keys:
        config_info.append("✗ No se encontraron claves SSH")
        config_info.append("Sugerencia: Ejecutar 'ssh-keygen -t rsa' para generar claves")
    
    # Verificar SSH agent
    try:
        agent_result = subprocess.run(['ssh-add', '-l'], capture_output=True, text=True)
        if agent_result.returncode == 0:
            config_info.append("✓ SSH Agent está ejecutándose con claves cargadas")
            config_info.append(f"Claves en agent: {agent_result.stdout.strip()}")
        else:
            config_info.append("✗ SSH Agent no tiene claves cargadas")
            config_info.append("Sugerencia: Ejecutar 'ssh-add' para cargar claves")
    except:
        config_info.append("? No se puede verificar SSH Agent")
    
    # Verificar archivo config
    config_file = os.path.join(ssh_dir, "config")
    if os.path.exists(config_file):
        config_info.append("✓ Archivo ~/.ssh/config existe")
    else:
        config_info.append("? Archivo ~/.ssh/config no existe (opcional)")
    
    return "\n".join(config_info)

# Herramientas de consulta para servidores Linux

@mcp.tool()
def get_system_info(host: str):
    '''
        Obtiene información básica del sistema Linux (OS, kernel, arquitectura).
    '''
    command = "uname -a && cat /etc/os-release 2>/dev/null || cat /etc/redhat-release 2>/dev/null || echo 'OS info not available'"
    return run_command(host, command)

@mcp.tool()
def get_disk_usage(host: str):
    '''
        Obtiene el uso de disco del servidor.
    '''
    command = "df -h"
    return run_command(host, command)

@mcp.tool()
def get_memory_info(host: str):
    '''
        Obtiene información de memoria RAM del servidor.
    '''
    command = "free -h && cat /proc/meminfo | head -10"
    return run_command(host, command)

@mcp.tool()
def get_cpu_info(host: str):
    '''
        Obtiene información del procesador.
    '''
    command = "cat /proc/cpuinfo | grep -E '(processor|model name|cpu cores|physical id)' | head -20"
    return run_command(host, command)

@mcp.tool()
def get_network_info(host: str):
    '''
        Obtiene información de red del servidor.
    '''
    command = "ip addr show && netstat -tuln 2>/dev/null | head -20 || ss -tuln | head -20"
    return run_command(host, command)

@mcp.tool()
def get_running_processes(host: str, limit: int = 20):
    '''
        Obtiene los procesos en ejecución del servidor.
    '''
    command = f"ps aux --sort=-%cpu | head -{limit + 1}"
    return run_command(host, command)

@mcp.tool()
def get_services_status(host: str):
    '''
        Obtiene el estado de los servicios del sistema.
    '''
    command = "systemctl list-units --type=service --state=running | head -20"
    return run_command(host, command)

@mcp.tool()
def get_uptime(host: str):
    '''
        Obtiene el tiempo de actividad del servidor.
    '''
    command = "uptime && who -b 2>/dev/null"
    return run_command(host, command)

@mcp.tool()
def get_log_tail(host: str, log_file: str = "/var/log/messages", lines: int = 50):
    '''
        Obtiene las últimas líneas de un archivo de log.
    '''
    command = f"tail -{lines} {log_file} 2>/dev/null || tail -{lines} /var/log/syslog 2>/dev/null || echo 'Log file not accessible'"
    return run_command(host, command)

@mcp.tool()
def search_in_logs(host: str, pattern: str, log_file: str = "/var/log/messages", lines: int = 10):
    '''
        Busca un patrón en los archivos de log.
    '''
    command = f"grep -i '{pattern}' {log_file} | tail -{lines} 2>/dev/null || grep -i '{pattern}' /var/log/syslog | tail -{lines} 2>/dev/null || echo 'Pattern not found or log not accessible'"
    return run_command(host, command)

@mcp.tool()
def get_users_info(host: str):
    '''
        Obtiene información de usuarios del sistema.
    '''
    command = "who && last | head -10 && cat /etc/passwd | grep -E ':(100[0-9]|[5-9][0-9][0-9]):' | cut -d: -f1,3,5"
    return run_command(host, command)

@mcp.tool()
def check_file_exists(host: str, file_path: str):
    '''
        Verifica si un archivo o directorio existe en el servidor.
    '''
    command = f"ls -la '{file_path}' 2>/dev/null && echo 'EXISTS' || echo 'NOT_EXISTS'"
    return run_command(host, command)

@mcp.tool()
def get_directory_contents(host: str, directory: str = "/"):
    '''
        Lista el contenido de un directorio.
    '''
    command = f"ls -la '{directory}'"
    return run_command(host, command)

@mcp.tool()
def get_port_status(host: str, port: int):
    '''
        Verifica si un puerto específico está abierto.
    '''
    command = f"netstat -tuln | grep ':{port} ' || ss -tuln | grep ':{port} ' || echo 'Port {port} not found in listening state'"
    return run_command(host, command)

@mcp.tool()
def get_installed_packages(host: str, package_filter: str = ""):
    '''
        Lista paquetes instalados (funciona con yum/dnf/apt).
    '''
    if package_filter:
        command = f"rpm -qa | grep -i '{package_filter}' 2>/dev/null || dpkg -l | grep -i '{package_filter}' 2>/dev/null || echo 'Package manager not found or no packages match'"
    else:
        command = "rpm -qa | head -20 2>/dev/null || dpkg -l | head -20 2>/dev/null || echo 'Package manager not found'"
    return run_command(host, command)

if __name__ == "__main__":
    # Inicialización y ejecución del servidor
    mcp.run(transport='stdio')

# Ejemplo de uso - CORREGIDO: llamar las funciones directamente sin asyncio.run()
if __name__ == "__main__xx":  # Solo para testing, cambiar a __main__ para ejecutar
    resp = run_command("bastion_ocp", "uname -a")
    conn = test_connectivity("bastion_ocp")
    print("Respuesta del comando:")
    print(resp)
    print("\nTest de conectividad:")
    print(conn)