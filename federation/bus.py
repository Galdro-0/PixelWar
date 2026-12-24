"""Topics Kafka de l'apprentissage fédéré et outils communs aux trois programmes."""
import asyncio
import json
import logging
import os
import signal
import time

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.errors import TopicAlreadyExistsError

SOURCE = "pixel.resolved"
ROUNDS, UPDATES, FORECASTS = "fl.rounds", "fl.updates", "fl.forecasts"
NODES = 4
# Le nœud garde ses coups sur son propre volume : le topic régional n'est qu'un
# tampon d'une heure. Un topic par région permet de n'abonner chaque nœud qu'au sien.
HOUR = {"retention.ms": "3600000"}
BROKER = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")


def region(node):
    return f"pixel.region.{node}"


def region_of(x, y):
    """Quadrant de la fresque : 0 nord-ouest, 1 nord-est, 2 sud-ouest, 3 sud-est."""
    return (x >= 50) + 2 * (y >= 50)


def now_ms():
    return time.time_ns() // 1_000_000


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode()


async def topics():
    """Création idempotente. Les trois programmes peuvent démarrer dans n'importe quel ordre."""
    admin = AIOKafkaAdminClient(bootstrap_servers=BROKER)
    await admin.start()
    try:
        names = [*(region(n) for n in range(NODES)), ROUNDS, UPDATES, FORECASTS]
        known = await admin.list_topics()
        for name in names:
            if name not in known:
                try:
                    await admin.create_topics([NewTopic(name, 1, 1, topic_configs=HOUR)])
                except TopicAlreadyExistsError:
                    pass
    finally:
        await admin.close()


def producer():
    return AIOKafkaProducer(bootstrap_servers=BROKER, enable_idempotence=True, linger_ms=5)


def consumer(*names, group=None, start="latest"):
    return AIOKafkaConsumer(*names, bootstrap_servers=BROKER, group_id=group, enable_auto_commit=False,
                            auto_offset_reset=start, fetch_max_wait_ms=200)


def run(main):
    """Relance le programme après une panne de Kafka ou de PostgreSQL, sauf arrêt demandé."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("aiokafka").setLevel(logging.ERROR)

    async def forever():
        task = asyncio.current_task()
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        while True:
            try:
                await topics()
                await main()
            except Exception:
                logging.exception("Interruption, reprise dans 3 s")
                await asyncio.sleep(3)

    try:
        asyncio.run(forever())
    except asyncio.CancelledError:
        logging.info("Arrêt demandé")
