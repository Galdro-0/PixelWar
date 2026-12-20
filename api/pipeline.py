"""Pont entre le journal Kafka et l'état transactionnel PostgreSQL."""
import asyncio
import json
import logging
from collections import defaultdict

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, NewTopic

from storage import now_ms

ACTIONS, RESULTS = "pixel.actions", "pixel.resolved"
logger = logging.getLogger("uvicorn.error")


def pixel_key(event):
    # L'ordre est nécessaire par case, pas sur l'ensemble de la grille.
    return f'{event["match_id"]}:{event["x"]}:{event["y"]}'.encode()


class Pipeline:
    def __init__(self, broker, store):
        self.broker = broker
        self.store = store
        self.last_ok = 0
        self.duplicates = 0
        # Messages de pixel.actions publiés mais pas encore lus par l'arbitre.
        self.lag = 0
        # Dernier offset connu de chaque partition de pixel.resolved.
        self.resolved_end = {}
        self.incoming = asyncio.Event()
        self.changed = asyncio.Event()
        self.tasks = []

    @property
    def healthy(self):
        return now_ms() - self.last_ok < 12_000 and all(not t.done() for t in self.tasks)

    async def start(self):
        self.admin = AIOKafkaAdminClient(bootstrap_servers=self.broker, request_timeout_ms=8000)
        await self.admin.start()
        topics = await self.admin.list_topics()
        missing = [NewTopic(n, num_partitions=3, replication_factor=1)
                   for n in (ACTIONS, RESULTS) if n not in topics]
        if missing:
            await self.admin.create_topics(missing)
        self.producer = AIOKafkaProducer(
            bootstrap_servers=self.broker, enable_idempotence=True, linger_ms=2,
            value_serializer=lambda event: json.dumps(event, separators=(",", ":")).encode(),
        )
        await self.producer.start()
        self.tasks = [asyncio.create_task(job()) for job in
                      (self.consume, self.publish, self.notify, self.probe)]
        self.last_ok = now_ms()

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if hasattr(self, "producer"):
            await self.producer.stop()
        await self.admin.close()

    async def probe(self):
        while True:
            try:
                topics = await asyncio.wait_for(self.admin.list_topics(), 6)
                if all(name in topics for name in (ACTIONS, RESULTS)):
                    self.last_ok = now_ms()
            except Exception:
                logger.warning("Contrôle du courtier Kafka indisponible")
            await asyncio.sleep(3)

    async def send(self, topic, events):
        pending = []
        for event in events:
            pending.append(await self.producer.send(topic, event, key=pixel_key(event)))
        await asyncio.gather(*pending)

    async def consume(self):
        # Après une erreur, repartir des derniers offsets validés, jamais du
        # dernier lot lu en mémoire. Réappliquer le dernier lot reste possible.
        while True:
            consumer = AIOKafkaConsumer(
                ACTIONS, bootstrap_servers=self.broker, group_id="pixelwar-arbiter",
                auto_offset_reset="earliest", enable_auto_commit=False, fetch_max_wait_ms=50,
            )
            try:
                await consumer.start()
                while True:
                    batch = await consumer.getmany(timeout_ms=400, max_records=500)
                    groups = defaultdict(list)
                    for records in batch.values():
                        for record in records:
                            action = json.loads(record.value)
                            groups[action["match_id"]].append(action)
                    for match_id, actions in groups.items():
                        count = await self.store.apply(match_id, actions)
                        self.duplicates += len(actions) - count
                        self.incoming.set()
                    if groups:
                        await consumer.commit()
                    await self.measure(consumer)
            except Exception:
                logger.exception("Arbitre suspendu, reprise depuis les offsets validés")
                await asyncio.sleep(2)
            finally:
                await consumer.stop()

    async def measure(self, consumer):
        """Retard en messages : dernier offset connu du courtier moins position lue."""
        lag = 0
        for partition in consumer.assignment():
            highwater = consumer.highwater(partition)
            if highwater is not None:
                lag += max(0, highwater - await consumer.position(partition))
        self.lag = lag

    async def publish(self):
        # Le journal SQL fait aussi office de boîte d'envoi transactionnelle.
        # Un arrêt après l'accusé Kafka peut rediffuser le même event_id.
        while True:
            try:
                self.incoming.clear()
                batch = await self.store.pending()
                if batch:
                    await self.send(RESULTS, batch)
                    await self.store.sent([event["seq"] for event in batch])
                else:
                    await asyncio.wait_for(self.incoming.wait(), 2)
            except asyncio.TimeoutError:
                continue
            except Exception:
                logger.exception("Publication différée")
                await asyncio.sleep(2)

    async def notify(self):
        # Consommateur indépendant de Spark. Un signal suffit pour les sockets,
        # la grille ordonnée est toujours relue dans le journal PostgreSQL.
        while True:
            consumer = AIOKafkaConsumer(
                RESULTS, bootstrap_servers=self.broker, group_id="pixelwar-web",
                auto_offset_reset="latest", fetch_max_wait_ms=50,
            )
            try:
                await consumer.start()
                async for record in consumer:
                    # Le highwater du courtier reste exact même si ce lecteur a du retard.
                    highwater = consumer.highwater(TopicPartition(RESULTS, record.partition))
                    self.resolved_end[record.partition] = max(highwater or 0, record.offset + 1)
                    self.changed.set()
            except Exception:
                logger.exception("Diffusion interrompue, reconnexion")
                await asyncio.sleep(2)
            finally:
                await consumer.stop()
