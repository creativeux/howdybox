"""Developer tooling that ships with the backend but is inert in it.

Nothing in the application imports this package (``tests/test_architecture.py``
fails the gate if anything does). It is here, inside the wheel, so a
deployment that installs core can extend it the same way it extends core.
"""
