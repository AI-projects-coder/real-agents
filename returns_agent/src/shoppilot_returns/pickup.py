"""The returns team's OWN tool: courier pickup slots. Local to this agent - nobody else needs it."""
import datetime as dt
import re


def pickup_slots(pincode: str) -> dict:
    """Available courier pickup slots for a return, for a 6-digit Indian PIN code. Use after a refund request was created."""
    if not re.fullmatch(r"\d{6}", pincode.strip()):
        return {"error": "pincode must be 6 digits"}
    start = dt.date.today() + dt.timedelta(days=1)
    days = [start + dt.timedelta(days=i) for i in range(3) if (start + dt.timedelta(days=i)).weekday() != 6]  # no Sundays
    return {"pincode": pincode, "slots": [f"{d.isoformat()} {w}" for d in days for w in ("10:00-13:00", "15:00-18:00")]}
