"""Create the schema and load synthetic clients and the instrument master (pulled from the mainframe stand-in)."""
import asyncio

import aiohttp
import asyncpg

from lab import config
from lab.adapters import secrets as secrets_mod
from lab.app.oms import PII_FIELDS
from lab.common.crypto import FieldCipher
from lab.data import synth


async def main():
    sec = secrets_mod.make("mi-oms")
    cipher = FieldCipher(await sec.get("pii-data-key"))
    conn = await asyncpg.connect(host=config.HOST, port=config.PORTS["postgres"], database=config.DB_NAME,
                                 user=config.DB_USER, password=await sec.get("db-password"))
    await conn.execute((config.ROOT / "lab" / "app" / "schema.sql").read_text())
    async with aiohttp.ClientSession() as s, s.get(config.url("externals") + "/refdata/instruments") as r:
        instr = await r.json()
    await conn.executemany("INSERT INTO instruments VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING",
                           [(i["symbol"], i["name"], i["currency"], i["lot_size"], i["ref_price"]) for i in instr])
    rows = []
    for c in synth.clients():
        cid = c["client_id"]
        rows.append((cid, *[cipher.enc(c[f], f"{cid}:{f}") for f in PII_FIELDS], c["country"], c["credit_limit"], c["per_order_limit"]))
    await conn.executemany("INSERT INTO clients(client_id, legal_name, tax_id, contact_email, address, country, credit_limit, per_order_limit) "
                           "VALUES($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT DO NOTHING", rows)
    print(f"seeded {len(rows)} clients, {len(instr)} instruments (pii_encryption={cipher.enabled})")
    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
