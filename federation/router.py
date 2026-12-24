"""Répartit les coups arbitrés entre les quatre régions de la fresque.

Il joue le rôle des capteurs : dans un déploiement réel, chaque nœud collecterait
directement les coups de sa région. Sans état, il se réplique jusqu'au nombre de
partitions de pixel.resolved : docker compose up -d --scale routeur=3.
"""
import json
import logging

import bus


async def main():
    source, sink = bus.consumer(bus.SOURCE, group="pixelwar-routeur", start="earliest"), bus.producer()
    await sink.start()
    try:
        await source.start()
        logging.info("Routeur prêt")
        while True:
            batch = await source.getmany(timeout_ms=500, max_records=2000)
            sent = []
            for records in batch.values():
                for record in records:
                    event = json.loads(record.value)
                    topic = bus.region(bus.region_of(event["x"], event["y"]))
                    # Même clé, même partition source : l'ordre par case est conservé.
                    sent.append(await sink.send(topic, record.value, key=record.key))
            for receipt in sent:
                await receipt
            if sent:
                # Valider après les accusés : un arrêt peut répéter un coup, jamais
                # en perdre. Le nœud écarte les répétitions par leur identifiant.
                await source.commit()
    finally:
        await source.stop()
        await sink.stop()


if __name__ == "__main__":
    bus.run(main)
