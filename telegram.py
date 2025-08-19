import os
import requests


URL_TELEGRAM = os.getenv("URL_TELEGRAM")
CHAT_ID = os.getenv("CHAT_ID")

def send_message(message: str) -> None:
    """
    Send a message to a Telegram bot.
    
    Args:
        message (str): The message to send.
    """
    if not URL_TELEGRAM or not CHAT_ID:
        print("Telegram URL or CHAT_ID is not set.")
        return
    
    payload = {
        "message": message,
        "chat_id": CHAT_ID
    }
    
    try:
        response = requests.post(URL_TELEGRAM, json=payload)
        response.raise_for_status()
        print("Message sent successfully.")
    except requests.RequestException as e:
        print(f"Failed to send message: {e}")

""" import requests
import json
 
url = "http://181.49.64.107:443/InventoriesOFSC/RS/cache/queue"
 
payload = json.dumps({
  "name_queue": "queue_telegram",
  "message": "Prueba de carga id 102"
})
headers = {
  'token': 'Bearer QXBpLmNhY2hlQXBp',
  'Content-Type': 'application/json',
  'Cookie': 'BIGipServer~PRODUCCION~POOL_Ecosistemafija=3023116460.16671.0000'
}
 
response = requests.request("PUT", url, headers=headers, data=payload)
 
print(response.text) """
 