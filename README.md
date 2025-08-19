Aplicación cliente para el consumo de Modelos de IA e integración con servidores de Model Context Protocol (MCP)

Simple server
siple_server.py
Apicación web y API Rest para interacción con agente de IA.

Manager MCP
mcp_manager.py - azure_mcp_manager.py
Clase para integración de interfaz web y API Rest con agente de IA que integra MCP, el primero usando modelos genericos, el segundo con modelos administrados con Azure openAI.

Servers
directorio
Contiene los diferentes archivos Python con las definiciones de los servidores MCP disponibles.

Config
directorio
Archivo de configuración de la aplicación con las variables a usar.

deploy.sh
Ejecutable para construir la imagen Docker y carga a registry Openshift para el despliegue