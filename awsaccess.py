from AWSIoTPythonSDK.MQTTLib import AWSIoTMQTTClient
import random
import util
import os
import Temp
import threading
import shared
import fileventqueue
from db.samee100_db import (
    agregar_a_cola,
    obtener_pendientes_reintento,
    marcar_enviado,
    marcar_error,
    descartar_eventos_agotados,
    limpiar_enviados_antiguos,
    contar_pendientes
)
mensaje_lock = threading.Lock()
mensaje_recibido = None

def on_connect(client, userdata, flags, rc):
    """Callback para confirmar la conexión exitosa a AWS IoT."""
    if rc == 0:
        util.logging.info("Conexión exitosa con AWS IoT.")
        # Suscribirse al tópico después de la conexión
        topic = os.getenv('TOPIC')  # Suponiendo que el tópico está configurado en tu .env
        client.subscribe(topic)
        util.logging.info(f"Suscripción al tópico {topic} exitosa.")
    else:
        util.logging.error(f"Conexión fallida con AWS IoT. Código de error: {rc}")

def on_disconnect(client, userdata, rc):
    """Callback para manejar la desconexión del cliente MQTT."""
    if rc != 0:
        util.logging.error(f"Desconexión inesperada de AWS IoT. Código de error: {rc}")
    else:
        util.logging.info("Desconexión exitosa de AWS IoT.")
        
def on_message(client, userdata, message):
    """Callback cuando se recibe un mensaje en un tópico."""
    global tunel
    # Decodificar el mensaje recibido
    payload = message.payload.decode("utf-8")
    util.logging.info(f"Mensaje recibido en el tópico {message.topic}: {payload}")
    
    # Aquí puedes procesar el mensaje, por ejemplo:
    try:
        recibir_mensaje(payload)  # Guardar el mensaje recibido en la variable compartida
        #data = json.loads(payload)  # Si el mensaje es JSON
        #with mensaje_lock:
        #    tunel = data 
            
    except Exception as e:
        util.logging.error(f"Error al procesar el mensaje: {e}")
        
def recibir_mensaje(payload):
    with shared.mensaje_lock:
        shared.mensaje_recibido = payload
        print("Mensaje recibido y guardado.")

def local_only():
    """Modo aislado opcional; un valor no reconocido bloquea por precaución."""
    value = os.getenv("SAMEE_LOCAL_ONLY", "false").strip().lower()
    return value not in ("false", "0", "no", "off")


def connect_to_aws_iot(client_id, endpoint, root_ca, private_key, certificate, port=8883):
    if local_only():
        util.logging.info("[AWS] Modo local: conexión bloqueada")
        return None
    # Crear el cliente MQTT con el ID del cliente
    #mqtt_client = AWSIoTMQTTClient(client_id + str(random.randrange(255)))
    mqtt_client = AWSIoTMQTTClient(client_id)
    
    # Configurar el endpoint (el host o dirección de AWS IoT)
    mqtt_client.configureEndpoint(endpoint, port)

    # Configurar los certificados y la clave privada
    mqtt_client.configureCredentials(root_ca, private_key, certificate)

    # Configurar algunos parámetros adicionales del cliente MQTT
    mqtt_client.configureAutoReconnectBackoffTime(1, 32, 20)
    mqtt_client.configureOfflinePublishQueueing(-1)  # Número ilimitado de publicaciones en cola
    mqtt_client.configureDrainingFrequency(2)  # Draining: 2 publicaciones/segundo
    mqtt_client.configureConnectDisconnectTimeout(30)  # Tiempo de espera de conexión (10 segundos)
    mqtt_client.configureMQTTOperationTimeout(5)  # Tiempo de espera de las operaciones MQTT (5 segundos)

     # Configurar callbacks
    mqtt_client.onConnect = on_connect
    
    #mqtt_client.onDisconnect = on_disconnect
    
    # Intentar conectar al cliente
    try:
        mqtt_client.connect()
        util.logging.info(f"Conexión exitosa con AWS IoT con el ID de cliente: {client_id}")
    except Exception as e:
        #util.log_event(f"Error: al conectar con AWS IoT: {str(e)}")
        util.logging.error(f"Error al conectar con AWS IoT: {str(e)}")
        mqtt_client = None

    return mqtt_client

def on_publish(client, userdata, mid):
    """Callback que se ejecuta cuando un mensaje es publicado correctamente."""
    util.logging.info(f"Mensaje publicado con ID {mid}.")

def publish_to_topic(mqtt_client, topic, message, qos=1):
    """
    Publica un mensaje en AWS IoT.

    Retorna:
        True  -> si la publicación fue aceptada por el cliente MQTT
        False -> si no hay cliente o se presentó error
    """

    if local_only():
        util.logging.info("[AWS] Modo local: publicación bloqueada")
        return False
    if mqtt_client:
        try:
            mqtt_client.on_publish = on_publish
            result = mqtt_client.publish(topic, message, qos)
            if result is not True:
                util.logging.warning("Publicación MQTT no confirmada por el cliente")
                return False
            util.logging.info("Publicación aceptada por el cliente MQTT")
            return True

        except Exception as e:
            util.logging.error(f"Error al publicar mensaje: {str(e)}")
            return False

    else:
        util.logging.info("El cliente MQTT no está conectado.")
        return False
   
def reenviar_pendientes_aws(mqtt_client, limit=50):
    """
    Reintenta enviar eventos pendientes almacenados en la tabla aws_queue.

    Esta función se llama cuando hay cliente MQTT disponible.
    Si AWS acepta el publish, marca el evento como sent.
    Si falla, incrementa attempts y mantiene el evento como pending.
    """

    if local_only():
        util.logging.info("[AWS_QUEUE] Modo local: reintentos pausados")
        return 0
    if not mqtt_client:
        util.logging.info("[AWS_QUEUE] No hay cliente MQTT para reenviar pendientes.")
        return 0

    enviados = 0

    try:
        pendientes = obtener_pendientes_reintento(limit=limit, max_attempts=20)

        if not pendientes:
            return 0

        util.logging.info(f"[AWS_QUEUE] Reintentando {len(pendientes)} eventos pendientes.")

        for evento in pendientes:
            queue_id = evento.get("id")
            medicion_id = evento.get("medicion_id")
            topic = evento.get("topic") or os.getenv("TOPIC")
            payload_json = evento.get("payload_json")

            try:
                ok = publish_to_topic(mqtt_client, topic, payload_json, qos=1)

                if ok:
                    marcar_enviado(queue_id, medicion_id)
                    enviados += 1
                    util.logging.info(f"[AWS_QUEUE] Evento {queue_id} enviado correctamente.")
                else:
                    marcar_error(queue_id, "publish_to_topic retornó False")
                    util.logging.error(f"[AWS_QUEUE] Evento {queue_id} no se pudo enviar.")

            except Exception as e:
                marcar_error(queue_id, e)
                util.logging.error(f"[AWS_QUEUE] Error reenviando evento {queue_id}: {str(e)}")

        descartados = descartar_eventos_agotados(max_attempts=20)

        if descartados:
            util.logging.error(f"[AWS_QUEUE] Eventos descartados por máximo de intentos: {descartados}")

        try:
            limpiar_enviados_antiguos(dias=7)
        except Exception as e:
            util.logging.error(f"[AWS_QUEUE] Error limpiando enviados antiguos: {str(e)}")

        return enviados

    except Exception as e:
        util.logging.error(f"[AWS_QUEUE] Error general reintentando pendientes: {str(e)}")
        return enviados  
    
def disconnect_from_aws_iot(mqtt_client):
    if mqtt_client:
        try:
            mqtt_client.disconnect()
            util.logging.info("Cliente MQTT desconectado con éxito.")
        except Exception as e:
            util.logging.error(f"Error: al desconectar el cliente MQTT: {str(e)}")
            #print(f"Error al desconectar el cliente MQTT: {str(e)}")
    else:
        print("El cliente MQTT no está conectado.")
    
# Función para manejar la conexión a AWS IoT
def connect_to_mqtt():
    if local_only():
        return None
    return connect_to_aws_iot(
        os.getenv('CLIENT_ID'),
        os.getenv('ENDPOINT'),
        os.getenv('ROOT_CA'),
        os.getenv('PRIVATE_KEY'),
        os.getenv('CERTIFICATE'),
        int(os.getenv('PORT'))
    )

# Función para publicar mediciones en AWS IoT
def publish_mediciones(mqtt_client, mediciones, medicion_id=None):
    """Publica o encola; el resultado confirma solo la aceptación local MQTT."""
    if local_only():
        util.logging.info("[AWS] Modo local: medición conservada localmente sin encolar")
        return "local_only"
    topic = os.getenv("TOPIC")
    hilo = threading.Thread(target=Temp.parpadear_led_500ms)
    hilo.start()
    try:
        try:
            reenviar_pendientes_aws(mqtt_client, limit=50)
        except Exception as exc:
            util.logging.error("[AWS_QUEUE] Error reintentando pendientes: %s", type(exc).__name__)
        try:
            if publish_to_topic(mqtt_client, topic, mediciones, qos=1):
                return "published"
        except Exception as exc:
            util.logging.error("[AWS] Error publicando: %s", type(exc).__name__)
        try:
            agregar_a_cola(payload=mediciones, topic=topic, medicion_id=medicion_id)
            return "queued"
        except Exception as exc:
            util.logging.error("[AWS_QUEUE] Error en cola SQLite: %s", type(exc).__name__)
            try:
                fileventqueue.agregar_evento(mediciones)
                return "queued_legacy"
            except Exception as fallback_exc:
                util.logging.error("[AWS_QUEUE] Error en respaldo: %s", type(fallback_exc).__name__)
                return "queue_error"
    finally:
        hilo.join()


def iniciar_recepcion_mensajes():
    if local_only():
        util.logging.info("[AWS] Modo local: recepción MQTT bloqueada")
        return
    #client_id = os.getenv("CLIENT_ID") + str(random.randrange(255)) #+ str(random.randrange(255))
    client_id = os.getenv("CLIENT_ID")
    endpoint = os.getenv("ENDPOINT")
    root_ca = os.getenv("ROOT_CA")
    private_key = os.getenv("PRIVATE_KEY")
    certificate = os.getenv("CERTIFICATE")
    topic = os.getenv("TUTOPIC")

    #mqtt_client = AWSIoTMQTTClient(client_id + str(random.randint(0, 100)))
    mqtt_client = AWSIoTMQTTClient(client_id)
    mqtt_client.configureEndpoint(endpoint, 8883)
    mqtt_client.configureCredentials(root_ca, private_key, certificate)
    mqtt_client.configureOfflinePublishQueueing(-1)
    mqtt_client.configureDrainingFrequency(2)
    mqtt_client.configureConnectDisconnectTimeout(10)
    mqtt_client.configureMQTTOperationTimeout(5)

    #mqtt_client.onMessage = on_message

    try:
        mqtt_client.connect()
        util.logging.info("[MQTT] Conectado y escuchando en segundo plano.")
        mqtt_client.subscribe(topic, 1, on_message)
    except Exception as e:
        util.logging.error(f"[MQTT] Error al conectar o suscribirse: {e}")
        return