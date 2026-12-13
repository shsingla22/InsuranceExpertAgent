"""Mock company systems. Each function is the code behind one file in agent/tools/.

In a real deployment these would call the policy database, the claims system
and so on. Here they read and change an in-memory copy of backend/db.json,
which lets a simulation check exactly what the agent did.
"""


def lookup_policy(db, policy_number):
    return db["policies"].get(policy_number)


def create_claim(db, policy_number, description, amount):
    claim = {"claim_id": f"C-{len(db['claims']) + 1}", "policy_number": policy_number,
             "description": description, "amount": amount}
    db["claims"].append(claim)
    return claim


def escalate_to_human(db, reason):
    db["escalations"].append({"reason": reason})
    return {"queued": True}


def calculate_quote(db, car_model, year, driver_age):
    base = 900 + max(0, 2026 - int(year)) * -15
    if int(driver_age) < 25:
        base += 400
    return {"yearly_premium": max(base, 500)}


def dispatch_tow(db, policy_number, location):
    job = {"job_id": f"T-{len(db['tow_jobs']) + 1}", "policy_number": policy_number, "location": location}
    db["tow_jobs"].append(job)
    return job
