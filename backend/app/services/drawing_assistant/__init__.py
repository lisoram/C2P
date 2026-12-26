"""
The assistant of the Verify and Part model pages (HANDOVER task 3), on the shared core
(app/services/assistant/core.py). The model only picks lookups and words the reply; every
fact comes from the lookups, which code runs, and the reply is checked against them.

The process plan's chat (app/services/process_plan/assistant.py) is separate.
"""
