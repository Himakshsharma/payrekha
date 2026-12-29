"""Connect an AI agent to PayRekha. This is all that an agent needs.

    from payrekha import Guard

    guard = Guard("http://localhost:8000", "agk_...")
    result = guard.pay(bill)        # the bill as the shop signed it
    result = guard.wait(result)     # until the owner has answered and the bank is done
    print(result.paid, result.message)

The key can ask for a payment and nothing else. It cannot change a limit or approve anything, so a
stolen key or a fooled agent stays inside the owner's limits.
"""

from payrekha.client import Guard, GuardError, Result

__all__ = ["Guard", "GuardError", "Result"]
