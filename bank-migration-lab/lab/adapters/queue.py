"""Messaging between the order path and the audit writer.
on-prem: the bank's message broker (a Redis list stands in for it).
azure:   an Azure queue via the real Azure SDK. The lab uses Storage Queues on Azurite because the
         Service Bus emulator needs a container runtime; the Azure design specifies Service Bus Premium."""
import json

from lab import config


class RedisQueue:
    kind = "onprem-broker"

    def __init__(self, redis, name):
        self.r, self.name = redis, name

    async def start(self):
        pass

    async def send(self, payload: list):
        await self.r.lpush(self.name, json.dumps(payload))

    async def receive(self, max_messages=32) -> list[tuple[object, list]]:
        items = await self.r.rpop(self.name, max_messages)
        return [(None, json.loads(i)) for i in (items or [])]

    async def ack(self, handles):
        pass

    async def depth(self) -> int:
        return await self.r.llen(self.name)

    async def close(self):
        pass


class AzureQueue:
    kind = "azure-queue"

    def __init__(self, conn_str, name):
        from azure.storage.queue.aio import QueueClient
        self.q = QueueClient.from_connection_string(conn_str, name)

    async def start(self):
        try:
            await self.q.create_queue()
        except Exception:
            pass

    async def send(self, payload: list):
        await self.q.send_message(json.dumps(payload, separators=(",", ":")))

    async def receive(self, max_messages=32):
        out = []
        async for m in self.q.receive_messages(messages_per_page=min(max_messages, 32), max_messages=max_messages, visibility_timeout=30):
            out.append((m, json.loads(m.content)))
        return out

    async def ack(self, handles):
        for m in handles:
            if m is not None:
                await self.q.delete_message(m)

    async def depth(self) -> int:
        return (await self.q.get_queue_properties()).approximate_message_count or 0

    async def close(self):
        await self.q.close()


async def make(secrets, redis, name="audit-events"):
    q = RedisQueue(redis, name) if config.PLATFORM == "onprem" else AzureQueue(await secrets.get("storage-connection-string"), name)
    await q.start()
    return q
