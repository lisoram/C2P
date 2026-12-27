"""
A small shared core for the assistants (Module 4 Phase F5 first; later verification and the
part model): a conversation where the model may only get facts by calling read-only lookups
that code runs, and its reply is checked against what those lookups returned. Each module
supplies its lookups, its checks and its fallback answers; nothing here knows about plans.
"""
