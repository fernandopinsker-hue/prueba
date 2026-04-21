"""
Resumen diario de mails del MEV (SCBA) - PP Abogados
Corre todos los dias a las 8 AM (hora Argentina)
"""

import imaplib
import smtplib
import email
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import decode_header
from datetime import date
import anthropic

GMAIL_USER = os.environ["GMAIL_USER"]
GMAIL_APP_PASSWORD = os.environ["GMAIL_APP_PASSWORD"]
ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
MEV_SENDER = "mev@scba.gov.ar"


def decode_str(value):
    if value is None:
        return ""
    decoded, encoding = decode_header(value)[0]
    if isinstance(decoded, bytes):
        return decoded.decode(encoding or "utf-8", errors="replace")
    return decoded


def get_body(msg):
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = str(part.get("Content-Disposition", ""))
            if ct == "text/plain" and "attachment" not in cd:
                payload = part.get_payload(decode=True)
                if payload:
                    body += payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
    return body.strip()


def fetch_mev_emails():
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(GMAIL_USER, GMAIL_APP_PASSWORD)
    imap.select("INBOX")

    # Buscar mails del MEV de hoy (leidos y no leidos)
    today = date.today().strftime("%d-%b-%Y")
    _, msg_nums = imap.search(None, f'FROM "{MEV_SENDER}" SINCE {today}')

    emails = []
    uids = msg_nums[0].split()

    for num in uids:
        _, data = imap.fetch(num, "(RFC822)")
        raw = data[0][1]
        msg = email.message_from_bytes(raw)

        emails.append({
            "uid": num,
            "asunto": decode_str(msg.get("Subject")),
            "de": decode_str(msg.get("From")),
            "fecha": decode_str(msg.get("Date")),
            "cuerpo": get_body(msg),
        })

    # Marcar todos como NO LEIDOS
    for num in uids:
        imap.store(num, "-FLAGS", "\\Seen")

    imap.close()
    imap.logout()
    return emails


def generar_resumen(emails):
    if not emails:
        return "No se recibieron notificaciones del MEV hoy.", ""

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    contenido = ""
    for i, m in enumerate(emails, 1):
        contenido += f"""
--- NOTIFICACION {i} ---
Asunto: {m['asunto']}
Fecha: {m['fecha']}
Cuerpo:
{m['cuerpo'][:2000]}
"""

    prompt = f"""Sos asistente de un estudio de abogados argentino (PP Abogados).
Recibiste las siguientes notificaciones del MEV (Mesa de Entradas Virtual del SCBA - Suprema Corte de Buenos Aires).

{contenido}

Tu tarea:
1. Hacer un resumen claro y conciso de cada notificacion (expediente, juzgado, tipo de acto, plazo si lo hay)
2. Para cada una, dar una recomendacion practica de que hacer (presentar escrito, acusar recibo, calcular vencimiento, etc.)
3. Indicar si hay URGENCIAS (plazos proximos a vencer)
4. Usar lenguaje juridico pero directo, sin rodeos

Formato de respuesta: usa HTML simple con titulos <h2>, parrafos <p>, listas <ul><li>, y resalta urgencias en <strong style="color:red">.
"""

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    resumen_html = response.content[0].text
    urgencias = "⚠️ HAY URGENCIAS - " if "color:red" in resumen_html else ""
    return resumen_html, urgencias


def enviar_resumen(resumen_html, urgencias, cantidad):
    hoy = date.today().strftime("%d/%m/%Y")
    asunto = f"{urgencias}Resumen MEV - {hoy} ({cantidad} notificacion{'es' if cantidad != 1 else ''})"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = asunto
    msg["From"] = GMAIL_USER
    msg["To"] = GMAIL_USER

    intro = f"""
<html><body>
<p style="color:#666;font-size:13px;">
  Resumen automatico generado a las 8:00 AM | {hoy}<br>
  Los mails originales del MEV quedaron marcados como <strong>NO LEIDOS</strong> en tu bandeja.
</p>
<hr>
"""
    cierre = """
<hr>
<p style="color:#999;font-size:12px;">PP Abogados | Sistema automatico de resumen MEV</p>
</body></html>
"""

    html_body = intro + resumen_html + cierre
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, GMAIL_USER, msg.as_string())

    print(f"Resumen enviado: {asunto}")


def main():
    print("Buscando notificaciones del MEV...")
    emails = fetch_mev_emails()
    print(f"Encontradas: {len(emails)} notificaciones")

    resumen_html, urgencias = generar_resumen(emails)
    enviar_resumen(resumen_html, urgencias, len(emails))


if __name__ == "__main__":
    main()
