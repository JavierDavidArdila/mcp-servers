#Consumo de webservis para el envio de SMS
import requests

def sendMessage(phone, message):
    url = "http://172.24.160.148:8080/EXP_SendMessageService/SendMessageServiceV1.0?wsdl"
    #structured XML
    template="""<ser:vos>
                    <obj:celNumber>{phone}</obj:celNumber>
                    <obj:message>{message}</obj:message>
                    <obj:origin>notif_WFM</obj:origin>
                    <obj:shortCode>87456</obj:shortCode>
                </ser:vos>"""
    body=template.format(phone=phone,message=message)

    payload=f"""<?xml version=\"1.0\" encoding=\"utf-8\"?>
                <soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ser="http://service.sendSmsMail.sisges.telmex.com.co" xmlns:obj="http://objects.sms.sendSmsMail.sisges.telmex.com.co">
                    <soapenv:Header/>
                        <soapenv:Body>
                            <ser:sendMassiveSMS>
                                <!--1 or more repetitions:-->
                                {body}
                            </ser:sendMassiveSMS>
                        </soapenv:Body>
                </soapenv:Envelope>"""
    # headers
    headers = {
    'Content-Type': 'text/xml; charset=utf-8'
    }
    # POST request
    response = requests.request("POST", url, headers=headers, data=payload)
    return response.status_code == 200